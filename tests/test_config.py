import unittest

from databrokers import config


class ConfigTest(unittest.TestCase):
    def bad(self, data, part):
        with self.assertRaisesRegex(config.ConfigError, part):
            config.parse(data)

    def test_defaults_and_overrides(self):
        parsed = config.parse({'defaults': {'per_day': 40}, 'people': {'a': {}, 'b': {'send': True, 'per_day': 20}}})
        self.assertEqual(parsed.run_at, '09:17')
        self.assertEqual([(p.slug, p.per_day, p.send, p.inbox) for p in parsed.people],
                         [('a', 40, False, False), ('b', 20, True, False)])

    def test_rejections(self):
        one = {'a': {}}
        self.bad({}, 'at least one')
        self.bad({'people': {}}, 'at least one')
        self.bad({'people': {'Alice': {}}}, 'lower-case')
        self.bad({'people': {'a-b': {}}}, 'lower-case')
        self.bad({'people': {'a' * 32: {}}}, 'lower-case')
        self.bad({'people': {'a': {'email': 'x@example.com'}}}, 'unknown key "email"')
        self.bad({'people': {'a': {'cycle_days': 90}}}, 'unknown key')
        self.bad({'people': one, 'defaults': {'name': 'x'}}, 'unknown key')
        self.bad({'people': one, 'port': 1}, 'unknown top-level')
        self.bad({'people': {'a': {'per_day': 5}}}, 'per_day must be 20 to 500')
        self.bad({'people': {'a': {'per_day': True}}}, 'whole number')
        self.bad({'people': {'a': {'send': 'false'}}}, 'true or false')
        self.bad({'people': {'a': 1}}, 'must be a table')
        for run_at in ('9:17', '24:00', 917):
            self.bad({'people': one, 'run_at': run_at}, 'run_at')

    def test_unknown_person(self):
        with self.assertRaisesRegex(config.ConfigError, 'Known: a'):
            config.parse({'people': {'a': {}}}).person('z')
