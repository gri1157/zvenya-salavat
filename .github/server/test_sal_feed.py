"""Переходы между источниками во время игры. Без сети, рабочих данных и подписчиков."""
import os
import tempfile
import unittest
from unittest.mock import patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, clear=True, ZV_DATA=folder, BOT_TOKEN="fake"):
    import api
import sal_feed


A = (120, "Артём Галимов", 1, 0)
B = (200, "Данил Алалыкин", 1, 1)


def se(*rows, final=False, stats=None):
    h, a = rows[-1][2:] if rows else (0, 0)
    return dict(goals=rows, period=3 if final else 1, pens=[], stats=stats,
                state=dict(code="finished" if final else "1st-period", home=h, guest=a))


def league(*rows, final=False, stats=None):
    goals = [dict(t=t, who=who, us=a, them=h, mine=i == 1, a=[]) for i, (t, who, h, a) in enumerate(rows)]
    h, a = rows[-1][2:] if rows else (0, 0)
    return dict(h=h, a=a, period=3 if final else 1, code="finished" if final else "1st-period",
                goals=goals, pens=[], snapshots={"3": stats} if stats else {}, stats=stats)


class Feed(unittest.TestCase):
    def setUp(self):
        self.st = dict(goals=["1:0", "1:1"], p=1, fin=False, src="se")
        self.prior = sal_feed.prior_score(self.st, {}, False)

    def select(self, t, express=None, official=None, **other):
        rows = dict(other, СЭ=express, КХЛ=official)
        return sal_feed.select(self.st, rows, self.prior, False, 1700000000+t,
                               api.choose_board, api.SE_CODE_P, api.SE_BREAK_P)

    def test_no_rollback_on_temporary_rows(self):
        for rows in [(A, (0, "Автор", 1, 1)), (B, A), (A, A), (B,), (), (A, (222, "Кто-то", 2, 0))]:
            for t in (2, 90):
                self.assertEqual(self.select(t, se(*rows)), (None, None))
            self.assertEqual(self.st["goals"], ["1:0", "1:1"])

    def test_confirmed_rollback_and_stale_votes(self):
        b = dict(h=1, a=0, period=1, code="1st-period")
        self.assertEqual(self.select(10, se(A), AllHockey=b), (None, None))
        self.assertEqual(self.select(41, se(A), league(A, B), AllHockey=b)[0]["goals"], [A, B])
        for t in (45, 90):
            self.assertEqual(self.select(t, se(A), AllHockey=b), (None, None))
        self.assertEqual(self.select(100, se(A), league(A)), (None, None))
        self.assertEqual(self.select(131, se(A), league(A))[0]["goals"], [A])
        self.assertTrue(self.st["verification"]["correction"])

    def test_slow_reserve_never_revokes_a_league_goal_alone(self):
        self.select(5, official=league(A, B))
        for t in (200, 231, 500, 720):
            self.assertEqual(self.select(t, se(A)), (None, None))
        self.assertEqual(self.select(725, official=league(A, B))[0]["goals"], [A, B])

    def test_interruption_resets_confirmation(self):
        self.select(0, se(A), league(A))
        self.select(15)
        self.assertEqual(self.select(35, se(A), league(A)), (None, None))
        self.assertEqual(self.select(66, se(A), league(A))[0]["goals"], [A])

    def test_restart_after_final_and_stats(self):
        self.st.update(fin=True, p=3, goals=["1:0"], board=dict(fin=True, period=3, us=0, them=1))
        self.prior = sal_feed.prior_score(self.st, {}, False)
        for t in (90, 180):
            self.assertEqual(self.select(t, se(final=True)), (None, None))
            self.assertEqual(self.select(t, se(A, B, final=True)), (None, None))
        stats = {"sog": [8, 12], "pim": [4, 6]}
        self.assertEqual(self.select(250, official=league(A, final=True, stats=stats))[0]["stats"], stats)
        self.assertEqual(self.select(340, se(A, final=True, stats={"sog": [7, 10]})), (None, None))

    def test_partial_box_score_is_not_official(self):
        self.assertTrue(self.select(20, se(A, B, final=True, stats={"sog": [28, 30], "pim": [9, 12]}))[0]["provisional"])
        item, _ = self.select(21, se(A, B, final=True, stats={"sog": [28, 30], "pim": [9, 12]}))
        self.assertEqual(item["stats"], {"sog": [28, 30]})

    def test_club_is_not_an_assistant(self):
        self.assertEqual(api.parse_goals("<div>03:30</div><b>Гол!</b><a>Галимов</a><div>Ак Барс</div>"),
                         [(210, "Галимов", [])])
        self.assertEqual(sal_feed.clean_assists(["Спартак", "Сучков"], "Спартак"), ["Сучков"])


if __name__ == "__main__":
    unittest.main()
