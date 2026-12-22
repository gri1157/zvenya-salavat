"""Branch-only paired benchmark. The tests get no credentials or external network."""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from evidence import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = {
    ROOT / '.github/workflows/check.yml': 'e785b20c7d71a051282f80314ac4671e372f1fbc691e03627339fa70c3082de0',
    HERE / 'ci.tsv': '390f5248aaffe10e288bd0b1a01af02165fc05c9332d182059ee0dcf1f381bc0',
    ROOT / 'index.html': 'b681314ed440c4afdc34a0e7c5ae674b46d88bc5e05d46c68cfa2235ae05e2de',
}


def contract():
    for path, expected in FILES.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            sys.exit('Review changed CI inputs before measuring: ' + path.name)
    with (HERE / 'ci.tsv').open() as f:
        jobs = list(csv.DictReader(f, delimiter='\t'))
    if len(jobs) != 62 or len({j['name'] for j in jobs}) != 62:
        sys.exit('Incomplete CI list')
    return jobs


def preflight():
    if ({name for _, name in socket.if_nameindex()} != {'lo'} or os.geteuid() == 0
            or os.access(ROOT / 'index.html', os.W_OK) or (ROOT / '.git').exists()
            or os.environ.get('ZV_QA_OFFLINE') != '1'):
        sys.exit('Isolation unavailable')
    import yaml
    import PIL
    from PIL import ImageFont, Image

    def output(*cmd):
        return subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=30).strip()
    if not shutil.which('jq') or not {'rus','eng'} <= set(output('tesseract', '--list-langs').splitlines()):
        sys.exit('Missing jq or OCR model')
    for font in ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf'):
        ImageFont.truetype(font, 20)
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp, 'probe.png')
        Image.new('RGB', (200, 100), 'white').save(image)
        for lang in ('eng', 'rus'):
            output('tesseract', image, 'stdout', '-l', lang)
    versions = output('node', '-e', """
        (async () => {
          const b = await require('playwright').chromium.launch();
          console.log(JSON.stringify([process.version,require('playwright/package.json').version,b.version()]));
          await b.close();
        })().catch(() => process.exit(1));
    """)
    return dict(node_playwright_chromium=json.loads(versions), pillow=PIL.__version__,
                yaml=yaml.__version__, python=sys.version.split()[0], ocr=output('tesseract','--version').splitlines()[0])


def check(job, dest):
    name = job['name']
    args = job['command'].split()
    if args[-1] in ('qa-shots', '/tmp/live-tabs'):
        args[-1] = str(dest / name)
    timeout = max(30, math.ceil(10 + 4 * float(job['estimate_s'])))
    started = time.monotonic()
    status, code, log = 'blocked', None, ''
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, TMPDIR=tmp, HOME=tmp, ZV_DATA=tmp + '/data', XDG_CACHE_HOME=tmp + '/cache')
        try:
            proc = subprocess.Popen(args, env=env, cwd=ROOT, stdin=subprocess.DEVNULL, start_new_session=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError as error:
            log = type(error).__name__
        else:
            try:
                raw = proc.communicate(timeout=timeout)[0]
                status = 'passed' if proc.returncode == 0 else 'failed'
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raw = proc.communicate()[0]
                status = 'timeout'
            code, log = proc.returncode, raw.decode(errors='replace')
    png = sum(p.stat().st_size > 0 for p in (dest / name).glob('*.png'))
    status, count = verify(job, status, log, png)
    row = dict(name=name, status=status, exit=code, count=count, png=png,
               timeout=timeout, seconds=round(time.monotonic() - started, 3))
    if status != 'passed':
        row['trace'] = re.findall(r'\b(?:\w+Error|Exception)\b|line [0-9]+', log)[-10:]
    print(dest.name, json.dumps(row), flush=True)
    return row


def monitor(stop, samples):
    # /proc belongs to this pair's private PID namespace.
    while not stop.is_set():
        pages = 0
        for stat in Path('/proc').glob('[0-9]*/statm'):
            try:
                pages += int(stat.read_text().split()[1])
            except (OSError, IndexError):
                pass
        samples.append(pages * os.sysconf('SC_PAGE_SIZE') / 2**20)
        stop.wait(.25)


def measure(jobs, workers, out):
    dest = out / f'w{workers}'
    dest.mkdir()
    order = jobs if workers == 1 else sorted(jobs, key=lambda j: -float(j['estimate_s']))
    stop, samples = threading.Event(), []
    meter = threading.Thread(target=monitor, args=(stop, samples))
    started, cpu = time.monotonic(), os.times()
    meter.start()
    try:
        with ThreadPoolExecutor(workers) as pool:
            rows = list(pool.map(lambda job: check(job, dest), order))
    finally:
        stop.set()
        meter.join()
    elapsed = time.monotonic() - started
    used = sum(os.times()[:4]) - sum(cpu[:4])
    return dict(workers=workers, seconds=round(elapsed, 3), cpu_s=round(used, 2),
                cpu_percent=round(100 * used / elapsed, 1), rss_mib=round(max(samples), 1),
                results=sorted(rows, key=lambda row: row['name']))


def main(out, pair):
    jobs = contract()
    versions = preflight()
    print('Offline preflight OK', versions, flush=True)
    runs = []
    for workers in ([2, 1] if pair == 2 else [1, 2]):
        runs.append(measure(jobs, workers, out))
        contract()
        data = dict(pair=pair, versions=versions, runs=runs, cpu_count=len(os.sched_getaffinity(0)))
        (out / 'results.json').write_text(json.dumps(data, indent=2))
        print('TIMING', json.dumps({k:v for k,v in runs[-1].items() if k != 'results'}), flush=True)
    if any(r['status'] != 'passed' for run in runs for r in run['results']):
        sys.exit('Incomplete pair')
    serial, parallel = sorted(runs, key=lambda r: r['workers'])
    print(f"PASS 62/62 x 2. Time saved: {100*(1-parallel['seconds']/serial['seconds']):.2f}%")


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve(), int(sys.argv[2]))
