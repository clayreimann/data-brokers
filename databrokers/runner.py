import os
import signal
import subprocess
import sys
import threading
import time

from . import files, job, metrics

PRIVATE = ('FDB_', 'SMTP_PASS', 'IMAP_PASS')
stopping = threading.Event()
child = None


def secret(kind, slug):
    return os.environ.get(f'{kind}_PASS_{slug.upper()}', '')


def child_env(slug):
    env = {key: value for key, value in os.environ.items() if not key.startswith(PRIVATE)}
    env['FDB_HOME'] = str(files.home(slug))
    for kind in ('SMTP', 'IMAP'):
        if secret(kind, slug):
            env[f'FDB_{kind}_PASS'] = secret(kind, slug)
    return env


def job_process(mode, slug):
    global child
    child = subprocess.Popen([sys.executable, '-m', 'databrokers.job', mode, slug], env=child_env(slug))
    try:
        return child.wait()
    finally:
        child = None


def stop(*_):
    stopping.set()
    if child:
        child.send_signal(signal.SIGTERM)


def today(now):
    return time.strftime('%Y-%m-%d', now)


def due(config, slug, now):
    """True once run_at has passed on a local day with no attempt yet."""
    attempted = files.read(files.meta(slug, 'attempt')).get('day', '')
    # ">=" so that a clock set back never earns a second batch.
    return time.strftime('%H:%M', now) >= config.run_at and not attempted >= today(now)


def run(person, now=None):
    """One attempt, on record before it starts so a crash loop cannot send twice."""
    record = files.meta(person.slug, 'attempt')
    previous = files.read(record)
    files.write(record, {'day': today(now or time.localtime())})
    code = job_process('run', person.slug)
    if code == job.BUSY:
        files.write(record, previous)
    elif code not in (0, job.FAILED) and not stopping.is_set():
        result = files.meta(person.slug, 'run')
        files.write(result, {**files.read(result), 'last_run': int(time.time()), 'sent': 0,
                             'mail_error': person.send or person.inbox})
        print(f'{person.slug}: run failed with exit code {code}', flush=True)
    return code


def snapshot(config):
    for person in config.people:
        if stopping.is_set():
            return
        job_process('snapshot', person.slug)


def tick(config, now):
    for person in config.people:
        if stopping.is_set():
            return
        try:
            if due(config, person.slug, now):
                if run(person, now) != job.BUSY:
                    metrics.publish(config)
        except Exception as problem:
            print(f'{person.slug}: {type(problem).__name__}: {problem}', flush=True)


def serve(config, web=None):
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, stop)
    if web:
        threading.Thread(target=web.serve_forever, daemon=True).start()
    print(f'serving {len(config.people)} people, daily at {config.run_at} {time.tzname[0]}', flush=True)
    refreshed = None
    while not stopping.is_set():
        if refreshed is None or time.monotonic() - refreshed >= 840:
            snapshot(config)
            metrics.publish(config)
            refreshed = time.monotonic()
        tick(config, time.localtime())
        stopping.wait(30)
