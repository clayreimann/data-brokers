"""220 days of the real engine and broker list, one job a day, patched transport."""

import collections
import os
import sys
from unittest import mock

from fuck_data_brokers import clock, replies, storage

from databrokers import job

from .support import Base

DAYS = 220
# Of each three brokers: one says deleted, one holds nothing, one never answers.
ANSWERS = ('We have deleted your personal information.', 'We found no records matching your information.', None)


class SimulationTest(Base):
    people = '[people.alice]\nsend = true\n'

    def test_first_pass_and_what_is_asked_again(self):
        sent = self.transport()
        self.profile('alice')
        self.answer_warning('alice')
        state = self.state('alice')
        # Saving a few thousand times adds minutes and changes nothing here.
        self.patch(mock.patch.object(storage, 'save', lambda _: None))
        person = self.config.person('alice')
        now = [1_800_000_000]
        self.patch(mock.patch.object(clock, 'now', lambda: now[0]))

        first_letters, mail, pending, answer_of = collections.defaultdict(list), [], {}, {}
        finished = None
        for day in range(DAYS):
            now[0] = 1_800_000_000 + day * clock.DAY
            for ref in pending.pop(day, []):
                replies.read_reply(state, ref, ANSWERS[answer_of[ref]])
            before = len(sent)
            self.assertTrue(job.routine(state, person)['ok'])
            mail.append(len(sent) - before)
            for _, _, label, ref, _ in sent[before:]:
                if label == 'request':
                    key = state['requests'][ref]['broker']
                    first_letters[key].append(day)
                    answer_of[ref] = list(first_letters).index(key) % 3
                    if ANSWERS[answer_of[ref]]:
                        pending.setdefault(day + 10, []).append(ref)
            if finished is None and job.eligible(state) <= set(first_letters):
                finished = day + 1

        eligible = job.eligible(state)
        groups = collections.defaultdict(list)
        for index, days in enumerate(first_letters.values()):
            groups[index % 3].append(days)
        again = {name: sum(1 for days in groups[i] if len(days) > 1) for i, name in enumerate(('done', 'no_record', 'silent'))}
        gaps = [days[1] - days[0] for group in groups.values() for days in group if len(days) > 1]
        labels = collections.Counter(label for _, _, label, _, _ in sent)
        states = collections.Counter(r['state'] for r in state['requests'].values())
        if os.environ.get('SIMULATION_REPORT'):
            sys.stderr.write(f'\neligible={len(eligible)} first_pass_days={finished} labels={dict(labels)} '
                             f'busiest_day={max(mail)} on_day={mail.index(max(mail)) + 1} total={len(sent)}\n'
                             f'brokers={ {k: len(v) for k, v in groups.items()} } asked_again={again} '
                             f'gap_days={min(gaps)}..{max(gaps)} states={dict(states)}\n'
                             f'first_60_days={mail[:80]}\n')

        self.assertLessEqual(finished, len(eligible) // 25 + 2)
        self.assertEqual(again['silent'], 0)
        self.assertGreater(again['done'], 0)
        self.assertGreater(again['no_record'], 0)
        self.assertEqual((min(gaps), max(gaps)), (180, 180))
        self.assertTrue(all(len(days) <= 2 for days in first_letters.values()))
