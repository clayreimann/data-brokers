import os
import signal
from unittest import mock

from fuck_data_brokers import outbound, records, storage, tracker

from databrokers import files, job

from .support import Base


class JobTest(Base):
    people = '[people.alice]\nsend = true\n'

    def setUp(self):
        super().setUp()
        self.sent = self.transport()
        self.profile('alice')
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        self.patch(mock.patch.object(storage, 'save', storage.save))

    def record(self):
        return files.read(files.meta('alice', 'run'))

    def test_consent_gate_holds_first_letters(self):
        self.assertEqual(self.run_job('alice'), 0)
        self.assertEqual(self.sent, [])
        state = self.state('alice')
        self.assertNotIn('letters_warning_accepted', state)
        self.assertEqual(len(records.unsent(state)), 25)
        self.assertTrue(files.read(files.meta('alice', 'status'))['consent'])

    def test_sends_the_daily_limit_once_answered(self):
        self.answer_warning('alice')
        self.run_job('alice')
        self.assertEqual(len(self.sent), 25)
        self.assertEqual(self.record()['sent'], 25)
        status = files.read(files.meta('alice', 'status'))
        self.assertEqual((status['contacted'], status['requests']['sent'], status['consent']), (25, 25, False))

    def test_stopping_part_way_keeps_what_went_out(self):
        self.answer_warning('alice')

        def breaks(profile, items, password=None, accepted=None):
            for item in items[:3]:
                accepted(item)
            raise OSError('connection lost with app-password')

        with mock.patch.object(outbound, 'smtp_send', breaks):
            self.assertEqual(self.run_job('alice'), job.FAILED)
        self.assertEqual(self.record(), {**self.record(), 'sent': 3, 'mail_error': True, 'last_success': 0})
        self.assertEqual(sum(1 for r in self.state('alice')['requests'].values() if r['sent_at']), 3)

    def test_sigterm_stops_after_the_letter_on_the_wire_is_saved(self):
        self.answer_warning('alice')

        def interrupted(profile, items, password=None, accepted=None):
            for number, item in enumerate(items):
                if number == 2:
                    os.kill(os.getpid(), signal.SIGTERM)
                accepted(item)

        with mock.patch.object(outbound, 'smtp_send', interrupted), self.assertRaises(SystemExit):
            self.run_job('alice')
        self.assertEqual(sum(1 for r in self.state('alice')['requests'].values() if r['sent_at']), 3)

    def test_confirmation_link_is_kept_for_the_person(self):
        def routine(state, *_):
            ref = next(iter(state['requests']))
            records.log(state['requests'][ref], 'Reply: click_link.')
            return {'sent': [], 'notes': []}

        self.answer_warning('alice')
        self.run_job('alice')
        with mock.patch.object(tracker, 'routine', routine):
            self.run_job('alice')
        self.assertIn('confirmation link', self.state('alice')['to_read'][0])
        self.assertEqual(files.read(files.meta('alice', 'status'))['replies'], 1)

    def test_unread_mailbox_is_a_mail_error(self):
        with mock.patch.object(tracker, 'routine', return_value={'sent': [], 'notes': ['Your mailbox was not read: no']}):
            self.assertEqual(self.run_job('alice'), job.FAILED)
        self.assertTrue(self.record()['mail_error'])

    def test_lock_held_elsewhere(self):
        self.patch(mock.patch.object(storage, 'LOCK_WAIT', 0))
        self.patch(mock.patch.object(storage, 'take', return_value=False))
        self.assertEqual(self.run_job('alice'), job.BUSY)
        self.assertEqual(self.record(), {})
