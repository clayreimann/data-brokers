"""One person's engine work, in a process that holds only that person's secrets."""

import copy
import os
import signal
import smtplib
import sys
import time

from fuck_data_brokers import clock, errors, inbound, outbound, records, roster, storage, tracker

from . import config, files

BUSY = 75
# The run failed and already recorded why.
FAILED = 3
LINK_REPLY = '  Reply: click_link.'


def eligible(state):
    """Keys of the email brokers the engine would write a first letter to."""
    registered = roster.registered_keys(state) if state.get('registered') else None
    skipped = set(state.get('skip', ()))
    return {key for key, broker in state['brokers'].items()
            if key not in skipped and (registered is None or key in registered)
            and tracker.eligible_first(state, key, broker, '', False)}


def snapshot(state, person):
    if not state.get('profile'):
        return {'setup': True}
    wanted, counts = eligible(state), {}
    for request in state['requests'].values():
        name = 'form' if records.form_waiting(request) else request['state']
        counts[name] = counts.get(name, 0) + 1
    return {
        'setup': False,
        'eligible': len(wanted),
        'contacted': len(wanted & {r['broker'] for r in state['requests'].values() if r['sent_at']}),
        'requests': counts,
        'letters': len(records.unsent(state)),
        'consent': person.send and tracker.needs_letters_warning(state),
        'forms': len(records.forms_waiting(state)),
        'replies': len(state.get('to_read', ())),
        # chase() also writes reminders, so it gets a copy
        'complaints': len(tracker.chase(copy.deepcopy(state))['complaints']),
    }


def stop_after_save():
    """Defer SIGTERM until the letter just accepted is on record."""
    stopping, save = [], storage.save

    def saving(state):
        save(state)
        if stopping:
            raise SystemExit(143)

    signal.signal(signal.SIGTERM, lambda *_: stopping.append(True))
    storage.save = saving


def redact(text):
    for name in ('FDB_SMTP_PASS', 'FDB_IMAP_PASS'):
        if os.environ.get(name):
            text = text.replace(os.environ[name], '***')
    return text


def routine(state, person):
    """tracker.routine, saved however it ends. Returns what to remember about the run."""
    if person.send:
        stop_after_save()
    before = {ref: len(r.get('log', ())) for ref, r in state['requests'].items()}
    done, error = {}, ''
    try:
        done = tracker.routine(state, person.per_day, person.send, person.inbox)
    except errors.Oops as problem:
        error = str(problem)
    except (OSError, smtplib.SMTPException) as problem:
        error = outbound.explain(problem)
    finally:
        sent = 0
        for ref, request in state['requests'].items():
            for line in request.get('log', ())[before.get(ref, 0):]:
                if '  Sent. ' in line or (line.endswith(' sent.') and not line.endswith('not sent.')):
                    sent += 1
                elif line.endswith(LINK_REPLY):
                    # The engine reports a confirmation link once and keeps nothing; keep it until "inbox" shows it.
                    name = state['brokers'][request['broker']]['name']
                    state.setdefault('to_read', []).append(
                        f'{clock.day(clock.now())}  {name}: they sent a confirmation link to open ({ref}).')
        del state.get('to_read', [])[:-50]
        storage.save(state)
    notes = done.get('notes', [])
    refused = [line for line in done.get('sent', ()) if tracker.REFUSED in line]
    unread = [n for n in notes if n.startswith(('Your mailbox was not read', inbound.MISSING_FOLDERS))]
    for line in notes + refused + ([error] if error else []):
        print(f'{person.slug}: {redact(line)}', flush=True)
    failed = bool(error or unread or (refused and not sent))
    return {'sent': sent, 'ok': not failed, 'mail_error': failed and (person.send or person.inbox)}


def main(mode, slug):
    person = config.load().person(slug)
    locked, code = False, 0
    try:
        with storage.one_at_a_time():
            locked = True
            state = storage.load()
            if mode == 'run':
                now, record = int(time.time()), files.read(files.meta(slug, 'run'))
                result = routine(state, person) if state.get('profile') else {'sent': 0, 'ok': False, 'mail_error': False}
                code = 0 if result['ok'] else FAILED
                files.write(files.meta(slug, 'run'), {
                    'last_run': now, 'last_success': now if result['ok'] else record.get('last_success', 0),
                    'sent': result['sent'], 'mail_error': result['mail_error']})
                print(f'{slug}: run finished, sent {result["sent"]}' if state.get('profile')
                      else f'{slug}: no profile yet; run "databrokers exec {slug} setup"', flush=True)
            files.write(files.meta(slug, 'status'), snapshot(state, person))
    except errors.Oops as problem:
        print(f'{slug}: {redact(str(problem))}', flush=True)
        return 1 if locked else BUSY
    return code


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
