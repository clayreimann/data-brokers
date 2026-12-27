"""databrokers [serve] | run [name] | exec <name> <engine args...> | status"""

import ctypes
import os
import signal
import subprocess
import sys
import time
from contextlib import suppress

from . import config, job, metrics, runner, web

USAGE = __doc__


def private_process():
    # Stops a child, running as the same user, reading every password from this process's /proc environ.
    with suppress(Exception):
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)


def engine(person, args):
    # A handler, not SIG_IGN: the engine must still get Ctrl+C.
    signal.signal(signal.SIGINT, lambda *_: None)
    return subprocess.call([sys.executable, '-m', 'fuck_data_brokers', *args], env=runner.child_env(person.slug))


def status(loaded):
    runner.snapshot(loaded)
    for person in loaded.people:
        view = metrics.person_view(person)
        todo = ', '.join(f'{kind}={count}' for kind, count in view['actions'].items() if count) or 'nothing'
        last = time.strftime('%Y-%m-%d %H:%M', time.localtime(view['last_success'])) if view['last_success'] else 'never'
        print(f'{person.slug}: contacted {view["contacted"]}/{view["eligible"]}, waiting {view["letters"]}, '
              f'last success {last}, needs: {todo}')


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    command, rest = (args[0], args[1:]) if args else ('serve', [])
    private_process()
    try:
        loaded = config.load()
        if command == 'serve' and not rest:
            port = os.environ.get('WEB_PORT')
            runner.serve(loaded, web.server(loaded, int(port)) if port else None)
        elif command == 'run' and len(rest) <= 1:
            codes = []
            for person in [loaded.person(rest[0])] if rest else loaded.people:
                codes.append(runner.run(person))
                if codes[-1] == job.BUSY:
                    print(f'{person.slug}: busy, try again')
            metrics.publish(loaded)
            return int(any(codes))
        elif command == 'exec' and rest:
            person = loaded.person(rest[0])
            code = engine(person, rest[1:])
            runner.job_process('snapshot', person.slug)
            metrics.publish(loaded)
            return code
        elif command == 'status' and not rest:
            status(loaded)
        else:
            print(USAGE)
            return 2
    except config.ConfigError as problem:
        print(f'config: {problem}')
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
