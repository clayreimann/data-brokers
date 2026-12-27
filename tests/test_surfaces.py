import http.client
import os
import re
import threading
from unittest import mock

from fuck_data_brokers import records

from databrokers import __main__, files, metrics, runner, web

from .support import NAMES, Base


class SurfaceBase(Base):
    people = '[people.alice]\n[people.bob]\nsend = true\ninbox = true\n'

    def value(self, text, name, **labels):
        wanted = ','.join(f'{k}="{v}"' for k, v in labels.items())
        return int(re.search(rf'^databrokers_{name}\{{{wanted}\}} (\d+)$', text, re.M).group(1))

    def action(self, text, person, kind):
        return self.value(text, 'action_required', person=person, kind=kind)


class MetricsTest(SurfaceBase):
    def test_every_kind_is_emitted_and_clear_when_clear(self):
        os.environ['SMTP_PASS_BOB'] = 'x'
        text = metrics.render(self.config)
        for slug in ('alice', 'bob'):
            for kind in metrics.KINDS:
                self.assertEqual(self.action(text, slug, kind), 0)

    def test_setup_and_credentials(self):
        self.run_job('alice', 'snapshot')
        text = metrics.render(self.config)
        self.assertEqual(self.action(text, 'alice', 'setup'), 1)
        self.assertEqual(self.action(text, 'bob', 'credentials'), 1)
        self.assertEqual(self.action(text, 'alice', 'credentials'), 0)

    def test_work_waiting(self):
        for slug in NAMES:
            self.profile(slug)
            self.run_job(slug)
        state = self.state('alice')
        state['to_read'] = ['one', 'two']
        first = next(r for r in state['requests'].values() if r['state'] == 'draft' and r.get('via') != 'form')
        first.update(state='sent', sent_at=1, due_at=2, reminded=1)
        self.save('alice', state)
        self.run_job('alice', 'snapshot')
        files.write(files.meta('bob', 'run'), {'mail_error': True, 'last_run': 5, 'sent': 2})
        text = metrics.render(self.config)
        waiting = self.state('alice')
        self.assertEqual(self.action(text, 'alice', 'forms'), len(records.forms_waiting(waiting)))
        self.assertGreater(self.action(text, 'alice', 'forms'), 0)
        self.assertEqual(self.action(text, 'alice', 'send_page'), 24)
        self.assertEqual(self.action(text, 'alice', 'replies'), 2)
        self.assertEqual(self.action(text, 'alice', 'complaints'), 1)
        self.assertEqual(self.action(text, 'bob', 'consent'), 1)
        self.assertEqual(self.action(text, 'bob', 'send_page'), 0)
        self.assertEqual(self.action(text, 'bob', 'mail_error'), 1)
        self.assertEqual(self.value(text, 'last_run_sent', person='bob'), 2)
        self.assertEqual(self.value(text, 'brokers_contacted', person='alice'), 1)
        self.assertGreater(self.value(text, 'brokers_eligible', person='alice'), 100)
        for private in (*NAMES.values(), 'example.com', 'Exampleton', 'Sampleworth'):
            self.assertNotIn(private, text)

    def test_file_is_world_readable_and_has_no_timestamps(self):
        target = self.root / 'textfile' / 'databrokers.prom'
        os.environ['METRICS_FILE'] = str(target)
        metrics.publish(self.config)
        self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        self.assertEqual(os.listdir(target.parent), ['databrokers.prom'])
        for line in target.read_text().splitlines():
            self.assertTrue(line.startswith('#') or len(line.rsplit('} ', 1)[1].split()) == 1, line)


class WebTest(SurfaceBase):
    def setUp(self):
        super().setUp()
        server = web.server(self.config, 0, '127.0.0.1')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def get(self, path, method='GET'):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode()

    def test_routes(self):
        self.profile('alice')
        self.run_job('alice')
        for path in ('/', '/metrics', '/healthz', '/alice/send', '/alice/forms', '/?x=1'):
            status, headers, body = self.get(path)
            self.assertEqual((status, headers['Cache-Control']), (200, 'no-store'), path)
        self.assertIn('color-scheme:light dark', self.get('/')[2])
        self.assertIn('href="/alice/send"', self.get('/')[2])
        self.assertIn('Open in my mail app', self.get('/alice/send')[2])
        self.assertEqual(self.get('/alice/send', 'HEAD')[::2], (200, ''))
        self.assertEqual(self.get('/bob/send')[0], 404)

    def test_nothing_else_is_served(self):
        self.profile('alice')
        self.run_job('alice')
        for path in ('/alice/status', '/alice/state.json', '/alice/outbox/send.html', '/alice/../alice/send',
                     '/alice/%2e%2e/state.json', '/../people.toml', '/%2e%2e/%2e%2e/etc/passwd', '//etc/passwd',
                     '/carol/send', '/alice/send/', '/metrics/../state.json'):
            status, _, body = self.get(path)
            self.assertEqual(status, 404, path)
            self.assertNotIn('Exampleton', body)
        for method in ('POST', 'PUT', 'DELETE'):
            self.assertEqual(self.get('/', method)[0], 501)

    def test_off_unless_a_port_is_set(self):
        serve = self.patch(mock.patch.object(runner, 'serve'))
        build = self.patch(mock.patch.object(web, 'server'))
        __main__.main([])
        build.assert_not_called()
        self.assertIsNone(serve.call_args[0][1])
