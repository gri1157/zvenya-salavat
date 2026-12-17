"""Возвращение игроков после пропуска. Запускаем тот же контроль, что в сборщике."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

FILE = Path(__file__).with_name('diff-report.py')
DAY = '2026-12-16'


class QualityCheck(unittest.TestCase):
    def setUp(self):
        # Сценарий дерби. Состав сокращён до двух вернувшихся и одного отсутствующего.
        raw = [[56, 'Шелдон Ремпал', 'F', 27, 11, 0, 0, 0], [89, 'Никита Щербаков', 'D', 21, 2, 0, 0, 0],
               [10, 'Запасной', 'D', 10, 0, 0, 0, 0]]
        self.old = dict(RAW=raw, GAMES=[dict(d='2026-12-06')], AH=[['2026-12-06', 27, 37, [], []]],
                        INJ={p[1]: ['травма'] for p in raw}, SE={'Шелдон Ремпал': [27]})
        self.new = deepcopy(self.old)
        self.new['GAMES'].append(dict(d=DAY, dr=[0, 1]))
        self.new['AH'].append([DAY, 34, 32, [], [[0, 1184, 0, 7], [1, 628, 0, 0]]])
        for row in self.new['RAW'][:2]:
            row[3] += 1
            del self.new['INJ'][row[1]]

    def compare(self, valid):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for name, doc in [('before', self.old), ('after', self.new)]:
                path = Path(folder) / name
                path.write_text(''.join('const %s=%s;\n' % (k, json.dumps(v)) for k, v in doc.items()))
                files.append(str(path))
            run = subprocess.run([sys.executable, str(FILE)] + files, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0 if valid else 1, run.stdout + run.stderr)
            self.assertIn('вышли на лёд' if valid else 'пропали записи', run.stdout)

    def test_confirmed(self):
        self.compare(True)

    def test_no_game(self):
        self.new['GAMES'].pop()
        self.compare(False)

    def test_old_protocol(self):
        self.new['AH'][-1][0] = '2026-12-06'
        self.compare(False)

    def test_no_ice_time(self):
        self.new['AH'][-1][4][0][1] = 0
        self.compare(False)

    def test_not_dressed(self):
        self.new['GAMES'][-1]['dr'].remove(1)
        self.compare(False)

    def test_no_increment(self):
        self.new['RAW'][0][3] -= 1
        self.compare(False)

    def test_another_player(self):
        self.new['INJ'].clear()
        self.compare(False)

    def test_other_dictionary(self):
        self.new['SE'].clear()
        self.compare(False)


if __name__ == '__main__':
    unittest.main()
