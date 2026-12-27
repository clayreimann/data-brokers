import json
import os
import tempfile
from pathlib import Path


def data_dir():
    return Path(os.environ.get('DATABROKERS_DATA', '/data')).resolve()


def home(slug):
    return data_dir() / 'people' / slug


def meta(slug, name):
    return data_dir() / 'meta' / f'{slug}.{name}.json'


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def write_text(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix='.', suffix='.tmp')
    try:
        with os.fdopen(handle, 'w') as output:
            output.write(text)
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write(path, value):
    write_text(path, json.dumps(value))
