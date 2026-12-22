"""Check the measurement contract without executing any workflow."""
import shlex
import subprocess
import unittest
import yaml

from bench import ROOT, contract, verify


def workflow(name):
    return yaml.load((ROOT / '.github/workflows' / name).read_text(), Loader=yaml.BaseLoader)


class Benchmark(unittest.TestCase):
    def test_same_jobs(self):
        commands = []
        for step in workflow('check.yml')['jobs']['check']['steps']:
            for line in step.get('run', '').splitlines():
                line = line.strip()
                if line.startswith('for suite in '):
                    loop = line.split(' in ')[1].split(';')[0].split()
                if line.startswith(('node ', 'python3 ')) and 'if' not in step:
                    for suite in loop if '$suite' in line else ('',):
                        commands.append(shlex.split(line.replace('$suite', suite)))
        self.assertEqual(commands, [row['command'].split() for row in contract()])
        self.assertEqual(len(commands), 62)

    def test_branch_only(self):
        wf = workflow('check-pairs.yml')
        self.assertEqual(list(wf['on']), ['push'])
        self.assertEqual(wf['on']['push']['branches'], ['codex/parallel-checks-stage-2'])
        self.assertEqual(wf['permissions'], {'contents': 'read'})
        steps = wf['jobs']['compare']['steps']
        self.assertEqual(steps[0]['with']['persist-credentials'], 'false')
        for step in steps:
            if 'run' in step:
                subprocess.run(['bash', '-n'], input=step['run'], text=True, check=True)
        self.assertIn('unshare --net', steps[-2]['run'])
        self.assertIn('env -i', steps[-2]['run'])

    def test_incomplete_or_failed(self):
        row = next(j for j in contract() if j['evidence'] == 'unittest')
        for log in ('', 'Ran 0 tests in 0s\nOK', 'Ran 10 tests in 0s\nOK (skipped=1)'):
            self.assertNotEqual('passed', verify(row, 'passed', log, 0)[0])
        self.assertEqual(verify(row, 'timeout', 'OK', 0)[0], 'timeout')
        self.assertEqual(verify(row, 'failed', 'OK', 0)[0], 'failed')
        self.assertEqual(verify(contract()[-1], 'passed', '{"ok":true}', 19)[0], 'partial')


if __name__ == '__main__':
    unittest.main()
