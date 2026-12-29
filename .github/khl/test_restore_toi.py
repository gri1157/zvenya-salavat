"""Изолированная догрузка времени на льду. Синтетические таблицы, без сети и реальных файлов данных."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


DAY = '2026-12-23'


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def player(number, role):
    row = [number, role] + [0] * 25
    row[13], row[14], row[26] = 1042, 19, 3.2
    return row


class RestoreTOI(unittest.TestCase):
    def setUp(self):
        self.data = {
            'GAMES': [{'d': DAY, 'o': 'Нефтехимик', 'h': 0, 'dr': [0, 1]}],
            'RAW': [[81, 'Мэттью Маджо', 'F', 2, 0, 0, 0, 0, '11:11'],
                    [4, 'Игрок Второй', 'D', 1, 0, 0, 0, 0, '12:25']],
            'AH': [['2026-12-21', 0, 0, [], [[0, 671, 0, 1]]],
                   [DAY, 50, 24, [], [[1, 745, 0, 1], [0, None, -1, 2]]]],
            'TOI_BAD': {DAY: [0, 1]}, 'KP': {DAY: []}, 'KG': {}, 'KT': {},
        }
        self.archive = {'d': DAY, 'id': 902384, 'h': 'Нефтехимик', 'a': 'Салават Юлаев'}
        self.names = {'81': 'Маджио Мэттью', '4': 'Второй Игрок'}
        self.game = dict(id=902384, date='23.12', h=0, opp='Нефтехимик',
                         P=[player(81, 'F'), player(4, 'D')], G=[], GK=[], GKT=[],
                         tm={key: [['0'] * 6] * 2 for key in
                             ('Командные показатели', 'Время владения шайбой и пройденная дистанция', 'Время на льду')})

    def update(self, twice=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'khl').mkdir()
            (root / 'data').mkdir()
            script = root / 'khl/kp_update.py'
            shutil.copyfile(Path(__file__).with_name('kp_update.py'), script)
            (root / 'data/league-games.json').write_text(encode({'g': {'902384': self.archive}}), encoding='utf8')
            source = root / 'source.json'
            source.write_text(encode({'C': [self.game], 'ND': self.names}), encoding='utf8')
            page = root / 'index.html'
            lines = ['const %s=%s;' % (key, encode(v) if key != 'RAW' else '[' + ',\n '.join(map(encode, v)) + ']')
                     for key, v in self.data.items()]
            page.write_text('\n'.join(lines), encoding='utf8')
            cmd = [sys.executable, '-B', str(script), str(page), str(source), '--force']
            subprocess.run(cmd, cwd=root, check=True, stdout=subprocess.DEVNULL)
            html = page.read_text(encoding='utf8')
            if twice:
                subprocess.run(cmd, cwd=root, check=True, stdout=subprocess.DEVNULL)
                self.assertEqual(page.read_text(encoding='utf8'), html)
            self.assertEqual(html.count('\n'), len(lines))
            result = {k: json.JSONDecoder().raw_decode(html.split('const ' + k + '=')[1])[0] for k in self.data}
            self.assertEqual(result['GAMES'], self.data['GAMES'])
            return result

    def test_restores_only_null_once(self):
        result = self.update(twice=True)
        self.assertEqual(result['AH'][-1][4], [[1, 745, 0, 1], [0, 1042, -1, 2]])
        self.assertEqual(result['TOI_BAD'], {DAY: [1]})
        self.assertEqual([r[8] for r in result['RAW']], ['14:16', '12:25'])

    def test_no_average_without_full_archive(self):
        self.data['RAW'][0][3] = 3
        self.data['TOI_BAD'][DAY] = [0]
        result = self.update()
        self.assertEqual(result['RAW'], self.data['RAW'])
        self.assertEqual(result['TOI_BAD'], {})

    def test_preserve_official_season_when_shifts_arrive(self):
        self.data['TOI_REF'] = {DAY: {'0': [None, 2], '1': [745, 0]}}
        result = self.update(twice=True)
        self.assertEqual(result['RAW'], self.data['RAW'])
        self.assertEqual(result['TOI_REF'][DAY]['0'], [1042, 2])
        self.assertEqual(result['AH'][-1][4][-1][1], 1042)
        self.data['TOI_REF'][DAY]['0'][0] = 891
        self.assertEqual(self.update()['AH'], self.data['AH'])

    def test_ambiguous_or_incomplete(self):
        for obj, key, bad in [(self.archive, 'd', '2026-12-22'), (self.game, 'id', 902385),
                              (self.archive, 'a', 'Торос'), (self.game, 'h', 1), (self.game, 'opp', 'Динамо Мн'),
                              (self.names, '81', 'Маджоров Мэттью'), (self.game, 'P', [player(81, 'F')]),
                              (self.game['P'][0], 0, 4), (self.game['P'][0], 13, 0),
                              (self.game['P'][0], 14, None), (self.game['P'][0], 26, 0),
                              (self.data['TOI_BAD'], DAY, 'all'), (self.data['TOI_BAD'], DAY, [1])]:
            with self.subTest(key=key, value=bad):
                old = obj[key]
                obj[key] = bad
                result = self.update()
                for name in ('TOI_BAD', 'RAW', 'AH'):
                    self.assertEqual(result[name], self.data[name])
                obj[key] = old


if __name__ == '__main__':
    unittest.main()
