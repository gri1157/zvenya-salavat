"""Синтетическая история Actions. Без сети, записи в main и запусков."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

import season_recovery as sr


def at(stamp):
    return datetime.fromisoformat('2026-12-' + stamp + '+05:00').astimezone(timezone.utc)


SLOT = '2026-12-30T08:30'
NOW = at('30T11:08:13')


def run(**changes):
    return dict(dict(id=1, path=sr.CALENDAR, head_branch='main', event='schedule',
                     display_title='Календарь сезона', status='completed',
                     conclusion='success', updated_at='2026-12-30T06:06:45Z'), **changes)


def jobs(_, when='30T11:05:00', result='success'):
    return [dict(conclusion='success', steps=[
        dict(name=sr.STEP, conclusion=result, started_at=at(when).isoformat())])]


class Recovery(unittest.TestCase):
    def test_clock(self):
        for t, expected in [('30T08:29:59', '2026-12-29T16:30'), ('30T08:30:00', ''),
                            ('30T09:29:59', ''), ('30T09:30:00', SLOT), ('30T16:29:59', SLOT),
                            ('30T16:30:00', ''), ('30T17:29:59', ''),
                            ('30T17:30:00', '2026-12-30T16:30'), ('31T00:00:01', '2026-12-30T16:30')]:
            self.assertEqual(sr.decide(at(t), [], jobs)[0], expected, t)

    def test_missing_and_delayed(self):
        previous = run(updated_at='2026-12-29T19:00:24Z')
        self.assertEqual(sr.decide(NOW, [previous], jobs)[0], SLOT)
        for event in ('schedule', 'workflow_dispatch', 'push'):
            self.assertFalse(sr.decide(NOW, [run(event=event)], jobs)[0])
        self.assertEqual(sr.decide(NOW, [run(head_branch='other')], jobs)[0], SLOT)

    def test_skip_is_not_success(self):
        for result in ['skipped', 'failure', 'cancelled']:
            self.assertEqual(sr.decide(NOW, [run()], lambda i: jobs(i, result=result))[0], SLOT)
        for result in ['failure', 'cancelled', 'timed_out']:
            self.assertEqual(sr.decide(NOW, [run(conclusion=result)], jobs)[0], SLOT)

    def test_job_started_in_previous_window(self):
        self.assertEqual(sr.decide(NOW, [run()], lambda i: jobs(i, '30T08:29:59'))[0], SLOT)
        self.assertFalse(sr.decide(NOW, [run()], lambda i: jobs(i, '30T08:30:00'))[0])

    def test_busy(self):
        for path in sr.WRITERS | {sr.CALENDAR}:
            for status in ['queued', 'pending', 'in_progress', 'waiting', 'requested']:
                self.assertFalse(sr.decide(NOW, [run(path=path, status=status, conclusion=None)], jobs)[0])
        self.assertEqual(sr.decide(NOW, [run(path='.github/workflows/check.yml', status='queued')], jobs)[0], SLOT)

    def test_one_reserve_even_after_failure(self):
        backup = run(event='workflow_dispatch', display_title=sr.PREFIX + SLOT, conclusion='failure')
        self.assertFalse(sr.decide(NOW, [backup], jobs)[0])
        self.assertEqual(sr.decide(at('30T17:35:00'), [backup], jobs)[0], '2026-12-30T16:30')

    def test_lock_and_late_schedule(self):
        active = run(id=2, status='in_progress', conclusion=None)
        self.assertEqual(sr.decide(at('30T08:30:01'), [active], jobs, current=2)[0], SLOT)
        for requested in ['', SLOT]:
            self.assertFalse(sr.decide(NOW, [active, run()], jobs, current=2, requested=requested)[0])
        self.assertFalse(sr.decide(at('30T16:30:00'), [active], jobs, current=2, requested=SLOT)[0])

    def test_partial_history(self):
        first = dict(workflow_runs=[run(id=2)], total_count=2)
        with patch.object(sr, 'api', side_effect=[first, dict(workflow_runs=[], total_count=2)]):
            with self.assertRaises(ValueError):
                sr.history(NOW)
        with patch.object(sr, 'api', side_effect=[first, dict(workflow_runs=[run()], total_count=2)]):
            self.assertEqual(len(sr.history(NOW)), 2)
        with patch.object(sr, 'api', return_value=dict(jobs=[], total_count=0)):
            with self.assertRaises(ValueError):
                sr.jobs(1)

    def test_disabled_or_inaccessible(self):
        with patch.dict(os.environ, MODE='watch'), patch.object(sr, 'api', side_effect=[
            dict(path=sr.CALENDAR, state='disabled_manually'), OSError('offline')
        ]):
            with self.assertRaises(ValueError):
                sr.main()
            with self.assertRaises(OSError):
                sr.main()


if __name__ == '__main__':
    unittest.main()
