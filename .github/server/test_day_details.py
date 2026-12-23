"""Общедоступный протокол. Сеть, рассылки и подключение Telegram не нужны."""
import threading
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import day_details as dd

D = "2026-12-20"
NEXT = "2026-12-21"
ROW = [D, "22:40", "Хозяева", "Гости", "Дома", 39]
NOW = int(datetime.fromisoformat(NEXT + "T00:10:00+03:00").timestamp())


def sample(live=True, assist=None):
    return dict(home=ROW[2], away=ROW[3], live=live, score=[1, 0],
                goals=[dict(time="03:12", side=0, assists=[assist] if assist else [])],
                pens=[dict(time="20:01", side=1, min=2)], stats={"pim": [0, 2]})


class Details(unittest.TestCase):
    def setUp(self):
        # Доступны только календарь и отчёт, нет даже методов отправки.
        cal = {lg:[ROW.copy()] for lg in dd.ds.LEAGUES}
        self.api = SimpleNamespace(season=lambda: cal, LIVE={}, TL={}, _t_games={})
        self.read = Mock(side_effect=lambda *args: sample())
        self.service = dd.Details(self.read)

    def load(self, offset=0, lg="khl", date=NEXT, teams=None, wait=2):
        return self.service.public(self.api, lg, date, *(teams or ROW[2:4]), now=NOW+offset, wait=wait)

    def test_only_fixture_in_ufa_day(self):
        self.assertIsNone(self.load(date=D))
        self.assertIsNone(self.load(teams=ROW[2:4][::-1]))
        self.assertIsNone(self.load(lg="other"))
        self.assertTrue(self.load(-7200)["upcoming"])
        self.read.assert_not_called()
        for lg in dd.ds.LEAGUES:
            g = self.load(lg=lg)["game"]
            self.assertEqual(g["date"], NEXT)
            self.assertEqual(g["goals"][0]["seconds"], 192)
            self.assertEqual(g["pens"][0]["period"], 2)
            self.assertEqual(self.read.call_args.args[1][0], D)
        self.assertEqual(self.read.call_count, 3)

    def test_shared_feed_corrections_and_full_replacement(self):
        self.load()
        self.load(5)
        self.assertEqual(self.read.call_count, 1)
        self.read.side_effect = [sample(assist="Поздняя передача"),
                                 dict(sample(), score=[0, 0]), sample(False), sample(True)]
        self.assertEqual(self.load(15)["game"]["goals"][0]["assists"], ["Поздняя передача"])
        revised = self.load(30)["game"]
        self.assertEqual(revised["goals"], [])
        self.assertTrue(revised["partial"])
        self.assertFalse(self.load(45)["game"]["live"])
        self.assertFalse(self.load(120)["game"]["live"])

    def test_failure_expires_live_data(self):
        self.load()
        self.read.side_effect = [None, OSError(), sample(False)]
        self.assertTrue(self.load(16)["stale"])
        self.assertIsNone(self.load(170)["game"])
        self.assertFalse(self.load(190)["stale"])

    def test_no_duplicate_requests_during_slow_refresh(self):
        block = threading.Event()
        self.read.side_effect = lambda *_: block.wait(3) and sample()
        try:
            self.assertTrue(self.load(wait=0)["pending"])
            self.assertTrue(self.load(wait=0)["pending"])
        finally:
            block.set()
        self.assertFalse(self.load()["pending"])
        self.read.assert_called_once()

    def test_shootout_and_mismatched_game(self):
        for live in (True, False):
            g = dict(sample(live), goals=[], stage="Б" if live else "", extra="" if live else "Б")
            checked = dd._verified(g, ROW, NEXT)
            self.assertFalse(checked.get("partial"))
            self.assertEqual(checked["goals"], [])
        self.assertIsNone(dd._verified(dict(sample(), home="Не тот клуб"), ROW, NEXT))

    def test_vhl_only_matching_id(self):
        key = dd.ds.key("vhl", ROW)
        with patch.object(dd.ds.board, "mapping", {"123456": [key, []]}), patch.object(dd.day_vhl, "load") as fetch:
            dd._read("vhl", ROW, NOW)
            fetch.assert_called_once_with(ROW, "123456", NOW, dd.ds.fetch)
            self.assertIsNone(dd._read("vhl", ROW[:5]+[42], NOW))


if __name__ == "__main__":
    unittest.main()
