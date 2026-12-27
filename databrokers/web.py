import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import files, metrics

WHAT = {
    'setup': 'No profile yet: <code>databrokers exec {slug} setup</code>',
    'consent': 'New letters are held until the warning is answered: <code>databrokers exec {slug} send --limit 1</code>',
    'credentials': 'No mail password: set <code>SMTP_PASS_{upper}</code> and restart',
    'mail_error': 'The last run could not send or read mail; see the container logs',
    'forms': '{count} forms to fill in, then <code>databrokers exec {slug} sent REF</code>',
    'replies': '{count} replies to read: <code>databrokers exec {slug} inbox</code>',
    'complaints': '{count} complaints ready: <code>databrokers exec {slug} chase</code>',
    'send_page': '{count} letters to send, then <code>databrokers exec {slug} sent all</code>',
}
PAGE = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff">
<meta name="theme-color" media="(prefers-color-scheme: dark)" content="#111418">
<title>Data brokers</title>
<style>:root{color-scheme:light dark;--bg:#fff;--fg:#14181d;--line:#d5d9de}
@media(prefers-color-scheme:dark){:root{--bg:#111418;--fg:#e6e9ed;--line:#333a43}}
body{background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif;max-width:42rem;margin:2rem auto;padding:0 1rem}
section{border-top:1px solid var(--line);padding:.5rem 0}a{color:inherit}progress{width:100%}
code{overflow-wrap:anywhere}@media print{:root{--bg:#fff;--fg:#000}}</style></head>
<body><h1>Data brokers</h1>'''
OWN_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
# The engine's pages carry an inline script for their copy buttons.
ENGINE_CSP = OWN_CSP + "; script-src 'unsafe-inline'"


def index(config):
    parts = [PAGE]
    for person in config.people:
        view, slug = metrics.person_view(person), html.escape(person.slug)
        todo = ''.join('<li>' + WHAT[kind].format(slug=slug, upper=slug.upper(), count=count) + '</li>'
                       for kind, count in view['actions'].items() if count)
        links = ' · '.join(f'<a href="/{slug}/{name}">{label}</a>'
                           for name, label in (('send', 'Letters to send'), ('forms', 'Forms'))
                           if (files.home(person.slug) / 'outbox' / f'{name}.html').is_file())
        parts.append(f'<section><h2>{slug}</h2>'
                     f'<p>{view["contacted"]} of {view["eligible"]} email brokers contacted</p>'
                     f'<progress max="{max(view["eligible"], 1)}" value="{view["contacted"]}"></progress>'
                     f'<ul>{todo or "<li>Nothing needs you.</li>"}</ul><p>{links}</p></section>')
    return ''.join(parts) + '</body></html>'


def handler(config):
    text, page = 'text/plain; charset=utf-8', 'text/html; charset=utf-8'
    routes = {
        '/': lambda: (page, OWN_CSP, index(config)),
        '/metrics': lambda: ('text/plain; version=0.0.4; charset=utf-8', OWN_CSP, metrics.render(config)),
        '/healthz': lambda: (text, OWN_CSP, 'ok\n'),
    }
    for person in config.people:
        for name in ('send', 'forms'):
            source = files.home(person.slug) / 'outbox' / f'{name}.html'
            routes[f'/{person.slug}/{name}'] = lambda source=source: (page, ENGINE_CSP, source.read_text('utf-8'))

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version, timeout = 'databrokers', '', 30

        def do_GET(self):
            route = routes.get(self.path.partition('?')[0])
            try:
                status, found = (200, route()) if route else (404, (text, OWN_CSP, 'not found\n'))
            except FileNotFoundError:
                status, found = 404, (text, OWN_CSP, 'no such page yet\n')
            kind, policy, body = found
            body = body.encode('utf-8')
            self.send_response(status)
            for name, value in (('Content-Type', kind), ('Content-Length', str(len(body))),
                                ('Cache-Control', 'no-store'), ('Content-Security-Policy', policy),
                                ('Referrer-Policy', 'no-referrer'), ('X-Content-Type-Options', 'nosniff')):
                self.send_header(name, value)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)

        do_HEAD = do_GET

        def log_message(self, *_):
            pass

    return Handler


def server(config, port, host='0.0.0.0'):
    return ThreadingHTTPServer((host, port), handler(config))
