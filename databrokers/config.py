import os
import re
import tomllib
from dataclasses import dataclass

SLUG = re.compile(r'[a-z][a-z0-9_]{0,30}')
RUN_AT = re.compile(r'([01][0-9]|2[0-3]):[0-5][0-9]')
DEFAULTS = {'per_day': 25, 'send': False, 'inbox': False}
# The engine never sends fewer than 20 a run, so a lower cap would be a lie.
PER_DAY = range(20, 501)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Person:
    slug: str
    per_day: int
    send: bool
    inbox: bool


@dataclass(frozen=True)
class Config:
    run_at: str
    people: tuple

    def person(self, slug):
        for person in self.people:
            if person.slug == slug:
                return person
        raise ConfigError(f'No person "{slug}" in the config. Known: {", ".join(p.slug for p in self.people)}')


def path():
    return os.environ.get('DATABROKERS_CONFIG', '/config/people.toml')


def _settings(table, where):
    if not isinstance(table, dict):
        raise ConfigError(f'{where} must be a table')
    for key, value in table.items():
        if key not in DEFAULTS:
            raise ConfigError(f'{where}: unknown key "{key}" (allowed: {", ".join(DEFAULTS)})')
        if type(value) is not type(DEFAULTS[key]):
            raise ConfigError(f'{where}: {key} must be {"true or false" if key != "per_day" else "a whole number"}')
    if 'per_day' in table and table['per_day'] not in PER_DAY:
        raise ConfigError(f'{where}: per_day must be {PER_DAY.start} to {PER_DAY.stop - 1}')
    return table


def parse(data):
    unknown = set(data) - {'run_at', 'defaults', 'people'}
    if unknown:
        raise ConfigError(f'unknown top-level key "{sorted(unknown)[0]}" (allowed: run_at, defaults, people)')
    run_at = data.get('run_at', '09:17')
    if not isinstance(run_at, str) or not RUN_AT.fullmatch(run_at):
        raise ConfigError('run_at must be a time such as "09:17"')
    defaults = {**DEFAULTS, **_settings(data.get('defaults', {}), '[defaults]')}
    people = data.get('people')
    if not isinstance(people, dict) or not people:
        raise ConfigError('add at least one [people.<name>] table')
    result = []
    for slug, table in people.items():
        if not SLUG.fullmatch(slug):
            raise ConfigError(f'person "{slug}": use lower-case letters, digits and _, starting with a letter, at most 31')
        result.append(Person(slug, **{**defaults, **_settings(table, f'[people.{slug}]')}))
    return Config(run_at, tuple(result))


def load():
    try:
        with open(path(), 'rb') as handle:
            data = tomllib.load(handle)
    except OSError as problem:
        raise ConfigError(f'cannot read {path()}: {problem.strerror}') from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as problem:
        raise ConfigError(f'{path()} is not valid TOML: {problem}') from None
    return parse(data)
