"""Независимо от даты последней игры в рабочем index.html."""
import unittest

from availability import FIELDS, const, fingerprint, jdump, reconcile, snapshot
from farm_moves import apply, latest_moves


class Availability(unittest.TestCase):
    def setUp(self):
        self.data = snapshot()
        self.old = [
            {n: ['травма', 'старая запись'] for n in ('Григорий Панин', 'Егор Сучков')},
            {'Семен Вязовой': ['травма', 'старая запись']},
            {'Григорий Панин': ['2026-12-04', 'ориентир'], 'Никита Щербаков': [None, 'нет даты']},
        ]
        self.data['before_sha256'] = fingerprint(self.old)

    def page(self, newer=False):
        # Минимальная копия формата страницы с исходным протоколом 16 декабря.
        data = snapshot()
        goalies = ['Семен Вязовой', 'Иван Бочаров', 'Никита Богданов',
                   'Илья Коновалов', 'Ярослав Мозговой', 'Илья Елин']
        names = data['trip']['players'] + data['toros']['players'] + list(data['left'])
        skaters = [n for n in names if n not in goalies]
        game = data['game']
        seconds = game['seconds']
        games = [{'d': game['date'], 'o': game['opponent']}]
        if newer:
            games.append({'d': '2026-12-18', 'o': 'соперник'})
        fields = dict(zip(FIELDS, self.old))
        fields['RAW'] = [[0, n] for n in skaters]
        fields['GAMES'] = games
        fields['AH'] = [[game['date'], 34, 32, [[n, seconds[n]] for n in goalies if seconds.get(n)],
                         [[i, seconds[n]] for i, n in enumerate(skaters) if seconds.get(n)]]]
        return ('const G=[' + ','.join('{name:"%s"}' % n for n in goalies) + '];\n' +
                '\n'.join('const %s=%s;' % (k, jdump(v)) for k, v in fields.items()))

    def test_full_audit(self):
        result = reconcile(self.page(), self.data)
        self.assertEqual(result, reconcile(result, self.data))
        inj, ginj, ret = [const(result, k)[0] for k in FIELDS]
        self.assertEqual(inj['Григорий Панин'][0], 'под вопросом')
        self.assertEqual(inj['Артём Земчёнок'][0], 'не в команде')
        self.assertEqual(ginj['Илья Коновалов'][0], 'не в команде')
        self.assertEqual(ginj['Илья Елин'][0], 'в Торосе')
        self.assertFalse(ret)
        self.assertEqual(len(inj) + len(ginj), 13)
        self.assertEqual(sum(r[0] == 'в Торосе' for r in {**inj, **ginj}.values()), 10)
        self.assertNotIn('Егор Сучков', inj)
        self.assertNotIn('Семен Вязовой', ginj)

    def test_trip_or_zero_minutes_not_enough(self):
        self.old[0]['Александр Комаров'] = ['травма', 'проверка']
        self.old[1]['Иван Бочаров'] = ['травма', 'проверка']
        self.data['before_sha256'] = fingerprint(self.old)
        result = reconcile(self.page(), self.data)
        self.assertIn('Александр Комаров', const(result, 'INJ')[0])
        self.assertIn('Иван Бочаров', const(result, 'GINJ')[0])

    def test_latest_farm_lineup_wins(self):
        skater, goalie = 'Егор Сучков', 'Иван Бочаров'
        teams = {
            'toros': {'from_sal': [{'name': skater, 'd': '2026-12-20'}, {'name': goalie, 'd': '2026-12-18'}]},
            'tolpar': {'from_sal': [{'name': skater, 'd': '2026-12-18'}, {'name': goalie, 'd': '2026-12-20'}]},
        }
        page = reconcile(self.page(), self.data)
        for club, rows in latest_moves(teams).items():
            page, changes = apply(page, rows, club)
            self.assertEqual(len(changes), 1)
        self.assertEqual(const(page, 'INJ')[0][skater][0], 'в Торосе')
        self.assertEqual(const(page, 'GINJ')[0][goalie][0], 'в Толпаре')
        teams['tolpar']['from_sal'][0]['d'] = '2026-12-20'
        self.assertEqual(latest_moves(teams)['toros'][0]['name'], skater)

    def test_newer_data(self):
        with self.assertRaisesRegex(ValueError, 'последнему матчу'):
            reconcile(self.page(newer=True), self.data)
        self.old[0]['Егор Сучков'][1] = 'новые сведения после игры'
        with self.assertRaisesRegex(ValueError, 'Статусы изменились'):
            reconcile(self.page(), self.data)

    def test_corrupted_evidence(self):
        self.data['game']['seconds']['Семен Вязовой'] = 0
        with self.assertRaisesRegex(ValueError, 'Игровое время'):
            reconcile(self.page(), self.data)
        self.data = snapshot()
        self.data['toros']['players'].append('Григорий Панин')
        with self.assertRaisesRegex(ValueError, 'ровно один раз'):
            reconcile(self.page(), self.data)


if __name__ == '__main__':
    unittest.main()
