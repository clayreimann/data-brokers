import os
import signal
import subprocess
import sys
import time
from unittest import mock

from databrokers import __main__, files, job, runner

from .support import Base


def at(text):
    return time.strptime(text, '%Y-%m-%d %H:%M')


class SecretTest(Base):
    def setUp(self):
        super().setUp()
        os.environ.update(SMTP_PASS_ALICE='alice-secret', IMAP_PASS_ALICE='alice-imap', SMTP_PASS_BOB='bob-secret',
                          SMTP_PASS_REMOVED='old-secret', FDB_SMTP_PASS='global', FDB_SIMPLELOGIN_API_KEY='key',
                          FDB_HOME='/elsewhere')

    def test_child_sees_only_its_own_secret(self):
        env = runner.child_env('bob')
        self.assertEqual({k: v for k, v in env.items() if k.startswith(('FDB_', 'SMTP_', 'IMAP_'))},
                         {'FDB_HOME': str(files.home('bob')), 'FDB_SMTP_PASS': 'bob-secret'})
        for other in ('alice-secret', 'alice-imap', 'old-secret', 'global', 'key'):
            self.assertNotIn(other, env.values())

    def test_exec_runs_the_engine_as_that_person(self):
        call = self.patch(mock.patch.object(subprocess, 'call', return_value=0))
        self.patch(mock.patch.object(runner, 'job_process', return_value=0))
        self.patch(mock.patch.object(signal, 'signal'))
        self.assertEqual(__main__.main(['exec', 'alice', 'send', '--limit', '1']), 0)
        args, env = call.call_args[0][0], call.call_args[1]['env']
        self.assertEqual(args, [sys.executable, '-m', 'fuck_data_brokers', 'send', '--limit', '1'])
        self.assertEqual(env['FDB_SMTP_PASS'], 'alice-secret')
        self.assertNotIn('bob-secret', env.values())


class ScheduleTest(Base):
    def setUp(self):
        super().setUp()
        self.patch(mock.patch.object(runner.metrics, 'publish'))
        self.ran = []
        self.codes = {}

        def process(mode, slug):
            self.ran.append(slug)
            code = self.codes.get(slug, 0)
            if isinstance(code, BaseException):
                raise code
            return code

        self.patch(mock.patch.object(runner, 'job_process', process))

    def test_waits_for_run_at_then_catches_up(self):
        runner.tick(self.config, at('2026-03-01 09:16'))
        self.assertEqual(self.ran, [])
        runner.tick(self.config, at('2026-03-01 23:00'))
        self.assertEqual(self.ran, ['alice', 'bob'])

    def test_once_per_day_across_restarts(self):
        for minute in ('09:17', '09:18', '15:00'):
            runner.tick(self.config, at(f'2026-03-01 {minute}'))
        self.assertEqual(self.ran, ['alice', 'bob'])
        runner.tick(self.config, at('2026-03-02 09:17'))
        self.assertEqual(len(self.ran), 4)

    def test_attempt_is_on_record_before_a_crash(self):
        self.codes = {'alice': SystemExit('power cut')}
        with self.assertRaises(SystemExit):
            runner.tick(self.config, at('2026-03-01 10:00'))
        self.codes = {}
        runner.tick(self.config, at('2026-03-01 10:01'))
        self.assertEqual(self.ran, ['alice', 'bob'])

    def test_a_failing_child_is_not_retried_today(self):
        self.configure('[people.alice]\nsend = true\n')
        self.codes = {'alice': 1}
        for _ in range(3):
            runner.tick(self.config, at('2026-03-01 10:00'))
        self.assertEqual(self.ran, ['alice'])
        self.assertTrue(files.read(files.meta('alice', 'run'))['mail_error'])

    def test_clock_set_back_sends_nothing(self):
        runner.tick(self.config, at('2026-03-02 10:00'))
        runner.tick(self.config, at('2026-03-01 10:00'))
        self.assertEqual(len(self.ran), 2)

    def test_one_person_failing_does_not_stop_the_others(self):
        self.codes = {'alice': OSError('boom')}
        runner.tick(self.config, at('2026-03-01 10:00'))
        self.assertEqual(self.ran, ['alice', 'bob'])

    def test_a_busy_lock_is_retried(self):
        self.codes = {'alice': job.BUSY}
        runner.tick(self.config, at('2026-03-01 10:00'))
        self.codes = {}
        runner.tick(self.config, at('2026-03-01 10:01'))
        self.assertEqual(self.ran, ['alice', 'bob', 'alice'])

    def test_run_now_counts_as_today(self):
        self.assertEqual(__main__.main(['run', 'alice']), 0)
        self.assertFalse(runner.due(self.config, 'alice', time.localtime()))


class ChildProcessTest(Base):
    """Real child processes, offline."""

    def test_damaged_state_fails_one_person_only(self):
        self.profile('bob')
        files.home('alice').mkdir(parents=True, mode=0o700)
        (files.home('alice') / 'state.json').write_text('{')
        os.environ.pop('FDB_HOME')
        with mock.patch('subprocess.Popen', _quiet(subprocess.Popen)):
            self.assertEqual(runner.run(self.config.person('alice')), 1)
            self.assertEqual(runner.run(self.config.person('bob')), 0)
        self.assertEqual(files.read(files.meta('alice', 'run'))['sent'], 0)
        self.assertGreater(files.read(files.meta('bob', 'run'))['last_success'], 0)
        self.assertGreater(files.read(files.meta('bob', 'status'))['eligible'], 100)


def _quiet(popen):
    return lambda *args, **kwargs: popen(*args, **kwargs, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
