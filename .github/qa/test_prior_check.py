"""Без сети. Только реальные проверки main могут убрать повтор полного задания."""
import subprocess
import unittest

import prior_check as ci

SHA = 'a' * 40
RUN = dict(path=ci.WORKFLOW, head_sha=SHA, head_branch='main', event='push',
           status='completed', conclusion='success', run_number=20, run_attempt=1, id=500)
JOB = dict(head_sha=SHA, head_branch='main', run_id=500, run_attempt=1,
           name=ci.JOB, status='completed', conclusion='success',
           steps=[dict(name=s, conclusion='success') for s in (ci.STEP, ci.UPLOAD)])
ACTIVE = dict(status='in_progress', conclusion=None)


class PriorCheck(unittest.TestCase):
    def lookup(self, runs, jobs):
        self.pauses, self.calls = [], []

        def get(path):
            self.calls.append(path)
            if path == f'workflows/check.yml/runs?branch=main&head_sha={SHA}&per_page=100':
                return {'workflow_runs': runs}
            return {'jobs': jobs(path) if callable(jobs) else jobs}

        return ci.previous(SHA, 21, get, self.pauses.append)

    def test_score_and_razbor_while_push_active_then_gate_after_completion(self):
        for number in (21, 22):
            self.assertEqual(self.lookup([dict(RUN, **ACTIVE), dict(RUN, run_number=number)],
                                         [dict(JOB, **ACTIVE)]), (500, 'идёт'))
            self.assertEqual(self.pauses, [])
        self.assertEqual(self.lookup([RUN], [JOB]), (500, 'прошла'))

    def test_never_skip_first_run_new_commit_or_other_source(self):
        for other in [dict(head_sha='b' * 40), dict(head_branch='feature'), dict(event='pull_request'),
                      dict(event='workflow_dispatch'), dict(path='.github/workflows/other.yml'),
                      dict(run_number=21), dict(run_number=22), dict(conclusion='cancelled'),
                      dict(conclusion='failure'), dict(conclusion='skipped')]:
            with self.subTest(other=other):
                self.assertIsNone(self.lookup([dict(RUN, **other)], [JOB]))
                self.assertEqual(len(self.calls), 1)

    def test_not_a_complete_check(self):
        for other in [dict(name='Без повторной проверки'), dict(run_id=499), dict(run_attempt=2),
                      dict(head_sha='b' * 40), dict(head_branch='feature'), dict(conclusion='skipped'),
                      dict(conclusion='failure'), dict(conclusion='timed_out'), dict(steps=[]),
                      dict(steps=JOB['steps'][:1]), dict(steps=JOB['steps'][1:])]:
            with self.subTest(other=other):
                self.assertIsNone(self.lookup([RUN], [dict(JOB, **other)]))

    def test_never_trust_successful_wrapper_without_a_real_job(self):
        self.assertIsNone(self.lookup([RUN], []))
        self.assertIsNone(self.lookup([RUN], [dict(JOB, name='Сверка запусков для коммита')]))

    def test_same_time_older_data_check_takes_priority(self):
        runs = [dict(RUN, event='workflow_run', run_number=n, id=480+n, **ACTIVE) for n in (22,21,20)]
        answers = iter([[], [dict(JOB, name='Сверка запусков для коммита')], [dict(JOB, **ACTIVE)]])
        self.assertEqual(self.lookup(runs, lambda _: next(answers)), (500, 'идёт'))
        self.assertEqual(self.pauses, [2, 4])
        self.assertEqual(set(self.calls[1::2]), {'runs/500/attempts/1/jobs?per_page=100'})

    def test_redelivery_after_rerun_checks_latest_attempt(self):
        r = dict(RUN, run_attempt=2, event='workflow_run')
        self.assertIsNone(self.lookup([r], [JOB]))
        self.assertIn('runs/500/attempts/2/jobs?per_page=100', self.calls)
        self.assertEqual(self.lookup([r], [dict(JOB, run_attempt=2)]), (500, 'прошла'))

    def test_unavailable_inconsistent_or_too_slow_history_runs_full(self):
        def fail(_):
            raise subprocess.TimeoutExpired('gh', 5)

        self.assertIsNone(self.lookup([RUN], fail))
        self.assertIsNone(self.lookup([{}], []))
        self.assertIsNone(self.lookup([dict(RUN, **ACTIVE)], []))
        self.assertEqual(self.pauses, [2, 4, 6])


if __name__ == '__main__':
    unittest.main()
