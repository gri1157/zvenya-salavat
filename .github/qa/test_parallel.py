"""Offline regression checks for the Actions runner."""
import io
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import parallel
from evidence import verify


class ParallelTests(unittest.TestCase):
    def test_checks(self):
        jobs = parallel.load_checks()
        names = {j['name'] for j in jobs}
        self.assertTrue({'pipelines', 'bot-release', 'postflight', 'midnight', 'postgame-audit',
                         'films-ui', 'delivery', 'group_delivery', 'live-tabs', 'restore-toi', 'check'} <= names)
        for job in jobs:
            script = next(s for s in job['command'].split() if s.startswith('.'))
            self.assertTrue((parallel.ROOT / script).is_file(), script)
        lines = (parallel.HERE / 'checks.tsv').read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'list'
            for broken in (lines[:1], lines[:62], lines + [lines[1]], lines + [lines[1].replace('pipelines', 'copy', 1)]):
                path.write_text('\n'.join(broken))
                with self.assertRaises(ValueError):
                    parallel.load_checks(path)

    def test_limit_and_failures(self):
        # The barrier requires actual overlap, even when one of the checks fails.
        seen = []
        barrier = threading.Barrier(2, timeout=5)
        def fake(job, out):
            seen.append((job['name'], threading.get_ident()))
            barrier.wait()
            return ('failed' if job['name'] == 1 else 'passed'), f"{job['name']} done"
        with patch.object(parallel, 'check', fake), redirect_stdout(io.StringIO()) as log:
            self.assertEqual(parallel.run([dict(name=i) for i in range(6)], None), 1)
        self.assertIn('FAIL 5/6 workers=2', log.getvalue())
        self.assertNotIn('PASS', log.getvalue())
        active = set()
        for line in log.getvalue().splitlines()[:-1]:
            name, state = line.split()
            if state == 'started':
                active.add(name)
            else:
                active.remove(name)
            self.assertLessEqual(len(active), 2)
        self.assertFalse(active)
        self.assertCountEqual([j for j, _ in seen], range(6))
        self.assertEqual(len({tid for _, tid in seen}), 2)

    def test_result(self):
        job = next(j for j in parallel.load_checks() if j['evidence'] == 'unittest')
        for text in ('', 'Ran 1 test in 0s\nOK', 'Ran 20 tests in 0s\nOK (skipped=1)',
                     'не проверено\nRan 20 tests in 1s\nOK'):
            self.assertNotEqual(verify(job, 'passed', text, 0)[0], 'passed')
        self.assertEqual(verify(job, 'passed', 'Ran 20 tests in 1s\nOK', 0)[0], 'passed')
        shots = next(j for j in parallel.load_checks() if j['name'] == 'live-tabs')
        self.assertEqual(verify(shots, 'passed', 'OK tabs', 2)[0], 'partial')

    def test_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            script = Path(tmp) / 'test.py'
            job = dict(name='fixture', command='python3 ' + str(script), evidence='markers', minimum='1', png='0')
            script.write_text("""import os, pathlib
p = pathlib.Path(os.environ['HOME'])
assert p == pathlib.Path(os.environ['TMPDIR']) == pathlib.Path(os.environ['ZV_DATA']).parent
(p / 'state').touch(exist_ok=False)
print("OK fixture")
""")
            self.assertEqual(parallel.run([job, job], Path(tmp)), 0)
            script.write_text('print("OK fixture")\nraise SystemExit(1)')
            self.assertEqual(parallel.check(job, Path(tmp))[0], 'failed')
            script.write_text('import time; time.sleep(10)')
            self.assertEqual(parallel.check(job, Path(tmp), timeout=.1)[0], 'timeout')


if __name__ == '__main__':
    unittest.main()
