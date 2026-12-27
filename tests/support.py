import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fuck_data_brokers import clock, outbound, person, registry, storage, tracker

from databrokers import config, files, job

PEOPLE = '''
[people.alice]
[people.bob]
'''
NAMES = {'alice': 'Alice Exampleton', 'bob': 'Bob Sampleworth'}


def offline(*_args, **_kwargs):
    raise OSError('tests never use the network')


class Base(unittest.TestCase):
    people = PEOPLE

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        keep = {k: v for k, v in os.environ.items()
                if not k.startswith(('FDB_', 'SMTP_PASS', 'IMAP_PASS', 'METRICS', 'WEB_'))}
        self.patch(mock.patch.dict(os.environ, {
            **keep, 'DATABROKERS_DATA': str(self.root / 'data'),
            'DATABROKERS_CONFIG': str(self.root / 'people.toml'),
            # Children inherit these, so their registry download fails too.
            'https_proxy': 'http://127.0.0.1:9', 'http_proxy': 'http://127.0.0.1:9', 'no_proxy': ''}, clear=True))
        self.configure(self.people)
        self.patch(mock.patch.object(registry, 'fetch', offline))
        self.patch(mock.patch('builtins.print'))

    def patch(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def configure(self, text):
        (self.root / 'people.toml').write_text(text)
        self.config = config.load()

    def home(self, slug):
        os.environ['FDB_HOME'] = str(files.home(slug))

    def profile(self, slug):
        self.home(slug)
        state = storage.load()
        person.set_profile(state, NAMES[slug], f'{slug}@example.com', '', '', '', 'california')
        storage.save(state)

    def state(self, slug):
        self.home(slug)
        return storage.load()

    def save(self, slug, state):
        self.home(slug)
        storage.save(state)

    def run_job(self, slug, mode='run'):
        self.home(slug)
        return job.main(mode, slug)

    def transport(self):
        """Stand in for the mail server: accept everything and remember it."""
        sent = []

        def send(profile, items, password=None, accepted=None):
            for item in items:
                sent.append((clock.now(), profile['email'], item['label'], item['ref'], password))
                accepted(dict(item, message_id=f'<{len(sent)}@example.com>'))

        os.environ['FDB_SMTP_PASS'] = 'app-password'
        self.patch(mock.patch.object(outbound, 'smtp_send', send))
        return sent

    def answer_warning(self, slug):
        """What the person does with "exec <slug> send --limit 1"."""
        state = self.state(slug)
        tracker.accept_letters_warning(state)
        self.save(slug, state)
