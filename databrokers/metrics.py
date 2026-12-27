import os
from importlib.metadata import version
from pathlib import Path

from . import files, runner

STATES = ('draft', 'sent', 'acknowledged', 'answered', 'refused', 'bounced', 'done', 'no_record',
          'suppressed', 'form', 'form_blocked', 'form_followup', 'id_wall')
KINDS = ('setup', 'consent', 'credentials', 'mail_error', 'forms', 'replies', 'complaints', 'send_page')


def person_view(person):
    status, run = files.read(files.meta(person.slug, 'status')), files.read(files.meta(person.slug, 'run'))
    smtp, imap = runner.secret('SMTP', person.slug), runner.secret('IMAP', person.slug)
    letters = status.get('letters', 0)
    actions = {
        'setup': int(status.get('setup', False)),
        'consent': int(status.get('consent', False)),
        'credentials': int(bool((person.send and not smtp) or (person.inbox and not (imap or smtp)))),
        'mail_error': int(run.get('mail_error', False)),
        'forms': status.get('forms', 0),
        'replies': status.get('replies', 0),
        'complaints': status.get('complaints', 0),
        'send_page': 0 if person.send else letters,
    }
    return {'slug': person.slug, 'actions': actions, 'letters': letters,
            'eligible': status.get('eligible', 0), 'contacted': status.get('contacted', 0),
            'requests': status.get('requests', {}), 'last_run': run.get('last_run', 0),
            'last_success': run.get('last_success', 0), 'sent': run.get('sent', 0)}


def render(config):
    views = [person_view(person) for person in config.people]
    lines = []

    def family(name, help_text, samples):
        lines.append(f'# HELP databrokers_{name} {help_text}')
        lines.append(f'# TYPE databrokers_{name} gauge')
        for labels, value in samples:
            text = ','.join(f'{key}="{label}"' for key, label in labels.items())
            lines.append(f'databrokers_{name}{{{text}}} {value}')

    def each(name, key, help_text):
        family(name, help_text, [({'person': v['slug']}, v[key]) for v in views])

    family('build_info', 'Engine version.', [({'engine_version': version('fuck-data-brokers')}, 1)])
    each('brokers_eligible', 'eligible', 'Email brokers the engine would write to.')
    each('brokers_contacted', 'contacted', 'Eligible email brokers with a request actually sent.')
    family('requests', 'Requests by engine state.',
           [({'person': v['slug'], 'state': s}, v['requests'].get(s, 0)) for v in views for s in STATES])
    each('letters_waiting', 'letters', 'Emails written and not sent.')
    each('last_run_timestamp_seconds', 'last_run', 'When the last run finished, 0 if never.')
    each('last_success_timestamp_seconds', 'last_success', 'When the last successful run finished, 0 if never.')
    each('last_run_sent', 'sent', 'Emails sent by the last run.')
    family('action_required', 'Things only a person can do, 0 when clear.',
           [({'person': v['slug'], 'kind': k}, v['actions'][k]) for v in views for k in KINDS])
    return '\n'.join(lines) + '\n'


def publish(config):
    target = os.environ.get('METRICS_FILE')
    if not target:
        return
    try:
        files.write_text(Path(target), render(config), 0o644)
    except OSError as problem:
        print(f'metrics not written: {problem}', flush=True)
