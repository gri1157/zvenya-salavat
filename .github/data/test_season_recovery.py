"""Синтетическая история Actions. Без сети, записи в main и запусков."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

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


class Morning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'workflows' / 'season-morning.yml'
        cls.jobs = yaml.load(path.read_text(encoding='utf8'), Loader=yaml.BaseLoader)['jobs']

    def execute(self, step, start, slot='', jump=0):
        # Исполняем команды из YAML. Только пересчёт времени GNU date настоящий.
        script = """
        date() {
          if [[ "$1" == +%s ]]; then echo "$NOW"; else /usr/bin/date "$@"; fi
        }
        sleep() { NOW=$((NOW + $1 + JUMP)); }
        gh() { echo "CALL $NOW $*"; }
        """ + self.jobs[step]['steps'][0]['run']
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.touch()
            env = dict(NOW=str(int(start.timestamp())), JUMP=str(jump), TZ='Asia/Yekaterinburg',
                       SLOT=slot, GH_REPO='test/test', GITHUB_OUTPUT=str(out), PATH=tmp)
            result = subprocess.run(['/bin/bash', '-e', '-c', script], env=env,
                                    capture_output=True, text=True, check=True, timeout=4)
            calls = [x for x in result.stdout.splitlines() if x.startswith('CALL ')]
            return out.read_text().strip(), calls

    def test_both_missed_mornings(self):
        for day, ready in [('01', '04:50'), ('02', '04:58')]:
            morning = '2027-01-' + day + 'T08:30'
            ready_at = datetime.fromisoformat('2027-01-' + day + 'T' + ready + '+05:00')
            target = datetime.fromisoformat(morning + '+05:00')
            self.assertEqual(self.execute('clock', ready_at), ('slot=' + morning, []))
            started = target.replace(hour=8, minute=29, second=8)
            self.assertEqual(self.execute('start', started, morning), ('', [
                f'CALL {int(target.timestamp())} api -X POST repos/test/test/actions/workflows/season.yml/dispatches'
                f' -f ref=main -f inputs[morning_slot]={morning}']))
            self.assertEqual(self.execute('clock', target), ('', []))

    def test_time_bounds(self):
        for stamp in ('30T02:44:59', '30T08:30:00', '30T16:30:00', '30T23:59:59'):
            self.assertEqual(self.execute('clock', at(stamp)), ('', []))
        for stamp in ('30T02:45:00', '30T05:13:02', '30T08:29:59'):
            self.assertEqual(self.execute('clock', at(stamp)), ('slot=' + SLOT, []))
        self.assertEqual(len(self.execute('start', at('30T08:30:07'), SLOT)[1]), 1)
        self.assertEqual(self.execute('start', at('30T09:30:00'), SLOT), ('', []))
        self.assertEqual(self.execute('start', at('30T08:29:56'), SLOT, 3600), ('', []))
        self.assertEqual(self.execute('start', at('31T08:30:00'), SLOT), ('', []))

    def test_timer_schedule_and_backup(self):
        timer = run(event='workflow_dispatch', display_title='Утренний календарь ' + SLOT)
        self.assertFalse(sr.decide(NOW, [timer], jobs, current=2)[0])
        self.assertFalse(sr.decide(NOW, [run()], jobs, current=2, requested=SLOT)[0])
        self.assertFalse(sr.decide(NOW, [timer], jobs)[0])
        self.assertEqual(sr.decide(NOW, [dict(timer, conclusion='failure')], jobs)[0], SLOT)
        self.assertFalse(sr.decide(at('30T16:30:00'), [], jobs, current=2, requested=SLOT)[0])

    def test_collect_scoped_to_morning(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = str(Path(tmp) / 'output')
            env = dict(MODE='collect', GITHUB_RUN_ID='2', GITHUB_OUTPUT=out,
                       MORNING_SLOT=SLOT, RECOVERY_SLOT='')
            with patch.dict(os.environ, env, clear=True), patch.object(sr, 'datetime') as dt, \
                    patch.object(sr, 'history', return_value=[]), patch.object(sr, 'api', return_value={
                        'path': sr.CALENDAR, 'state': 'active'}):
                dt.now.side_effect = [at('30T08:30:01'), at('30T16:30:00')]
                sr.main()
                sr.main()
                self.assertEqual(Path(out).read_text().splitlines(), ['slot=' + SLOT, 'slot='])
                os.environ['RECOVERY_SLOT'] = SLOT
                dt.now.side_effect = [NOW]
                with self.assertRaises(ValueError):
                    sr.main()


if __name__ == '__main__':
    unittest.main()
