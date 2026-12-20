"""Матчи дня. Изолированный календарь, сторонних запросов нет."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import matchdays as md

D = "2026-12-19"
SAL = "Салават Юлаев"
ROW = [D, "14:30", SAL, "Адмирал", "Уфа", 123]
GAME = dict(d=D, h=SAL, a="Адмирал", s=[2, 1], x="ОТ",
            per=[[1, 0], [0, 0], [0, 1], [1, 0]], sh=[34, 22],
            gl=[[755, 0, "Шипачёв", ["Жаровский", "Алалыкин"], "БОЛ"],
                [3448, 1, "Шулак", ["Муранов"], "БОЛ"], [3780, 0, "Цулыгин", ["Алалыкин"], "РАВ"]])


class MatchDays(unittest.TestCase):
    def test_ufa_sort_leagues_rollover(self):
        cal = {"khl": [ROW, [D, "8:00", "А", "Б", "", 10], [D, "23:10", "Г", "Д", "", 123]],
               "vhl": [[D, "", "Торос", "Молот", "", 123]], "mhl": [[D, "?", "А", "Б", "", 123], []]}
        days = md.build(cal, {"123": GAME}, [[], [], []])
        self.assertEqual(list(map(len, days[D])), [2, 1, 1])
        self.assertEqual([row[0] for row in days[D][0]], ["10:00", "16:30"])
        self.assertEqual(days["2026-12-20"][0][0][0], "01:10")
        self.assertIsNone(days["2026-12-20"][0][0][4])
        self.assertEqual(days[D][1][0], ["", "Торос", "Молот", "", None])
        self.assertEqual(days[D][2][0][0], "")

    def test_score_only_matching_protocol_and_complete_authors(self):
        def score(game):
            return md.build({"khl": [ROW]}, {"123": game}, [[dict(d=D, home=True, o="Адмирал", us=1, them=1,
                                                                      on=True, period=3)], [], []])[D][0][0][4]
        self.assertEqual(score(GAME), [[2, 1], "ОТ", GAME["per"], [34, 22], GAME["gl"], False])
        self.assertFalse(score(dict(GAME, gl=GAME["gl"][1:]))[4])
        for change in ({"d": "2026-12-17"}, {"a": "Динамо"}, {"s": [0, 0]}):
            self.assertIsNone(md.result(dict(GAME, **change), D, SAL, "Адмирал"))
        self.assertTrue(md.result(dict(GAME, a="Динамо Минск"), D, SAL, "Динамо Мн"))

    def test_standby_live_and_result_away(self):
        raw = [D, "", "Молот", "Торос", "", 9]
        data = dict(d=D, home=False, o="Молот", us=2, them=1, per={"now":{"sog":[22, 34]}, "ps":[{"sc":[2, 1]}]})
        def match(*changes):
            return md.build({"vhl":[raw]}, {}, [[], [dict(data, **c) for c in changes], []])[D][1][0][4]
        self.assertIsNone(match({"on":False, "us":0, "them":0}))
        self.assertIsNone(match({"on":True, "period":0}))
        self.assertIsNone(match({"fin":True, "home":True}))
        self.assertEqual(match({"on":True, "period":1}), [[1, 2], "", [[1, 2]], [34, 22], [], True])
        self.assertEqual(match({"fin":True}, {"on":False, "us":0})[0], [1, 2])

    def test_local_schedule_without_protocol_file(self):
        season = {"vhl":[[D, "17:00", "Торос", "Молот", "", 7]]}
        api = SimpleNamespace(season=lambda:season, LIVE={}, TL={},
                              _t_games={"toros":([], [dict(d=D, o="Молот", home=True, us=3, them=1)])})
        with patch.object(md, "PROTOCOLS", Path("/missing-for-test.json")), patch.object(md, "_cache", {}):
            days = md.public(api)
            self.assertIs(md.public(api), days)
            self.assertEqual(days["days"][D][1][0][4][0], [3, 1])
            api.season = lambda: {}
            self.assertEqual(md.public(api), {"days": {}})


if __name__ == "__main__":
    unittest.main()
