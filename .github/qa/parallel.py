"""Run each offline check once on the same runner, with at most two in flight."""
import csv
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from pathlib import Path

from evidence import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load_checks(path=HERE / 'checks.tsv'):
    with path.open(encoding='utf-8') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    if len(rows) < 62:
        raise ValueError('Incomplete check list')
    names, commands = set(), set()
    for row in rows:
        name, args = row['name'], tuple(row['command'].split())
        if (not re.fullmatch(r'[a-z0-9_-]+', name) or name in names or args in commands
                or len(args) < 2 or args[0] not in ('node', 'python3')
                or int(row['minimum']) < 1 or int(row['png']) < 0):
            raise ValueError(f'Invalid or duplicate check: {name}')
        names.add(name)
        commands.add(args)
    # The estimates affect order only. New or slower checks keep the same timeout.
    return sorted(rows, key=lambda j: -float(j['estimate_s']))


def check(job, out, timeout=300):
    start = time.monotonic()
    args = job['command'].split()
    if args[-1] in ('qa-shots', '/tmp/live-tabs'):
        args[-1] = str(out / Path(args[-1]).name)
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
        env = dict(os.environ, TMPDIR=tmp, HOME=tmp, ZV_DATA=tmp + '/data', XDG_CACHE_HOME=tmp + '/cache')
        with subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=log, stderr=subprocess.STDOUT, start_new_session=True) as proc:
            try:
                status = 'passed' if proc.wait(timeout=timeout) == 0 else 'failed'
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                status = 'timeout'
        log.seek(0)
        text = log.read().decode(errors='replace')
    png = 0
    if int(job['png']):
        png = sum(p.stat().st_size > 0 for p in Path(args[-1]).glob('*.png'))
    status, count = verify(job, status, text, png)
    line = f"{job['name']} {status} exit={proc.returncode} count={count} png={png} {time.monotonic()-start:.2f}s"
    if status != 'passed':
        line += '\n' + '\n'.join('  | ' + s for s in text[-4000:].splitlines())
    return status, line


def run(jobs, out):
    start = time.monotonic()
    log_lock = Lock()

    def execute(job):
        # Publish completion before this worker can take the next check.
        with log_lock:
            print(f"{job['name']} started", flush=True)
        status, line = check(job, out)
        with log_lock:
            print(line, flush=True)
        return status == 'passed'

    with ThreadPoolExecutor(max_workers=2) as pool:
        passed = sum(pool.map(execute, jobs))
    ok = passed == len(jobs) and bool(jobs)
    print('PASS' if ok else 'FAIL', f'{passed}/{len(jobs)} workers=2 elapsed={time.monotonic()-start:.2f}s')
    return 0 if ok else 1


if __name__ == '__main__':
    if ({name for _, name in socket.if_nameindex()} != {'lo'} or os.geteuid() == 0
            or os.access(ROOT / 'index.html', os.W_OK) or (ROOT / '.git').exists()
            or os.environ.get('ZV_QA_OFFLINE') != '1' or os.environ.get('BOT_TOKEN')):
        sys.exit('Offline isolation unavailable')
    print('Offline: loopback only, source read-only', flush=True)
    sys.exit(run(load_checks(), Path(sys.argv[1]).resolve()))
