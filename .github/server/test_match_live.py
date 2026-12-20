"""Выездная игра с «Ак Барсом». Изолированный опрос без сети и отправки в Telegram."""
import copy
import os
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch

DATA = tempfile.TemporaryDirectory()
with patch.dict(os.environ, ZV_DATA=DATA.name, BOT_TOKEN="test"):
    import api


DAY = "2026-12-16"
KICK = 1797438600  # 19:30 МСК, 21:30 Уфы
GAME = {"o": "Ак Барс", "home": False, "kickoff": KICK}
OUR = (67, "Егор Сучков", 0, 1)
THEIR = (105, "Евгений Дадонов", 1, 1)


def express(*goals, code="1st-period", period=1, pens=(), stats=None):
    h, a = goals[-1][2:] if goals else (0, 0)
    return dict(period=period, goals=list(goals), pens=list(pens), stats=stats,
                state=dict(code=code, home=h, guest=a, type="", ot=0))


class LiveMatch(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = stack.enter_context(tempfile.TemporaryDirectory())
        teams = {k: {"on": False} for k in api.TEAMS}
        stack.enter_context(patch.multiple(api, DATA=path, TOKEN="", _cache={}, LIVE={"on": False},
                                           TL=teams, NATL=teams["nat"], _t_next={}))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть отключена")))
        self.telegram = stack.enter_context(patch.object(api, "tg", return_value={"ok": True}))
        self.out = stack.enter_context(patch.object(api, "push", return_value=[]))
        self.read = stack.enter_context(patch.object(api, "read_sources"))
        for name, value in (("calendar", {DAY: GAME}), ("chat_mk", {}), ("sr_match_id", None),
                            ("sm_goals", []), ("our_surnames", {"Сучков", "Броссо"}), ("group_push", None)):
            stack.enter_context(patch.object(api, name, return_value=value))

    def tick(self, elapsed, se=None, reserve=None, second=None, league=None):
        self.out.reset_mock()
        self.read.return_value = copy.deepcopy({"СЭ": se, "AllHockey": reserve, "LiveSport": second, "КХЛ": league})
        api.live_tick(KICK + elapsed)
        self.telegram.assert_not_called()
        return [call.args[0] for call in self.out.call_args_list]

    def score(self):
        return api.LIVE["us"], api.LIVE["them"]

    def test_today_preview_and_start(self):
        html = ('<noscript><a href="/stat/khl/2027/335/match/99631-Ak_Bars_Salavat_Yulaev/preview">'
                '16.12.2026 19:30 КХЛ Ак Барс - Салават Юлаев (0:0) </a></noscript>')
        self.assertIsNone(api.allhockey_board(html, "sal", DAY, "Ак Барс"))
        active = html.replace("(0:0)", "(1:2) 2-й период")
        row = api.allhockey_board(active, "sal", DAY, "Ак Барс")
        self.assertEqual((row["ko"], row["home"]), (KICK, False))
        self.assertIsNone(api.allhockey_board(active, "sal", "2026-12-01", "Ак Барс"))
        self.assertEqual(self.tick(-60, express(code="not-started", period=0)), [])
        msg = self.tick(5, express(code="not-started", period=0))
        self.assertEqual(msg, ["🏒 Матч начинается!\nАк Барс — Салават Юлаев"])
        self.tick(100, reserve=row)
        self.assertEqual(self.score(), (2, 1))

    def test_two_boards_overrule_wrong_scorer(self):
        reserve = api.board_state("1-й период", 0, 1)
        wrong = express((72, "Евгений Дадонов", 1, 0))
        messages = self.tick(100, wrong, reserve, reserve)
        self.assertEqual(self.score(), (1, 0))
        self.assertEqual(api.LIVE["goals"], [])
        self.assertTrue(any("Ак Барс 0:1 Салават Юлаев" in text for text in messages))
        self.assertFalse(any("Дадонов" in text for text in messages))
        self.tick(110, express(OUR), reserve)
        self.assertFalse(any(c.kwargs.get("kind") == "goal" for c in self.out.call_args_list))
        self.assertEqual(api.LIVE["goals"][0]["who"], "Егор Сучков")

    def test_incomplete_page_and_outage_keep_feed(self):
        self.tick(130, express(OUR, THEIR))
        for t, source in [(140, None), (150, express(period=0, code="not-started")),
                          (160, express(OUR)), (170, express(OUR))]:
            self.assertEqual(self.tick(t, source), [])
            self.assertEqual(self.score(), (1, 1))
            self.assertEqual(len(api.LIVE["goals"]), 2)
        self.assertEqual(self.tick(180, express(OUR, THEIR)), [])

    def test_protocol_returns_after_sports(self):
        sr = "<div>1:07</div><div>Гол!</div><div>Сучков</div>"
        with patch.object(api, "sr_match_id", return_value="ak-bars-vs-salavat"), \
                patch.object(api, "fetch", return_value=sr):
            self.tick(650)
            self.assertEqual(self.score(), (1, 0))
        self.tick(660, express(OUR, THEIR))
        self.assertEqual(self.score(), (1, 1))
        self.assertEqual([c.kwargs["goal"] for c in self.out.call_args_list if c.kwargs.get("goal")],
                         [(DAY, 1, 1)])
        self.assertEqual(api.LIVE["goals"][0]["who"], "Егор Сучков")

    def test_confirmed_league_correction_after_sports(self):
        sr = "<div>1:07</div><div>Гол!</div><div>Сучков</div>"
        with patch.object(api, "sr_match_id", return_value="ak-bars-vs-salavat"), \
                patch.object(api, "fetch", return_value=sr):
            self.tick(650)
        self.assertEqual(self.score(), (1, 0))
        self.out.reset_mock()
        self.read.return_value = {"КХЛ": dict(period=1, h=0, a=0, code="1st-period",
                                              goals=[], pens=[], snapshots={}, stats=None)}
        for sec in (680, 711, 750, 795, 830, 840):
            api.live_tick(KICK + sec)
        self.assertEqual(self.score(), (0, 0))
        self.assertEqual(sum("отменён" in c.args[0] for c in self.out.call_args_list), 1)
        self.assertEqual(api.load("sent")[DAY + "live"]["goals"], [])
        self.assertEqual(api.LIVE["goals"], [])
        self.assertEqual(self.tick(850, express(OUR)), [])
        self.assertTrue(any("ГОЛ «САЛАВАТА»" in text for text in self.tick(900, express((815, OUR[1], 0, 1)))))

    def test_unconfirmed_drop_and_return_of_opponent_goal(self):
        self.tick(130, express(OUR, THEIR))
        self.assertEqual(self.tick(140, express(OUR)), [])
        out = self.tick(170, express(OUR))
        self.assertEqual(out, [])
        self.assertEqual(self.score(), (1, 1))
        self.assertEqual(self.tick(180, express(OUR)), [])
        self.assertEqual(self.tick(190, express(OUR, THEIR)), [])
        self.assertEqual(self.score(), (1, 1))

    def test_score_before_protocol_then_correction(self):
        ahead = express()
        ahead["state"]["guest"] = 1
        self.tick(100, ahead)
        self.assertEqual(self.score(), (1, 0))
        self.assertEqual(api.LIVE["goals"], [])
        league = dict(h=0, a=0, period=1, code="1st-period", goals=[], pens=[], snapshots={})
        self.assertEqual(self.tick(110, express(), league=league), [])
        self.assertTrue(any("отменён" in m for m in self.tick(140, express(), league=league)))
        self.assertEqual(self.score(), (0, 0))
        self.assertTrue(any("ГОЛ «САЛАВАТА»" in m for m in self.tick(155, express(OUR))))

    def test_break_penalty_and_older_period(self):
        pens = [(0, "Девин Броссо", ""), (85, "Devin Brosseau", ""),
                (85, "Девин Броссо", "подножка"), (85, "Евгений Дадонов", "задержка")]
        self.tick(100, express())
        break_page = express(code="break_first", pens=pens, stats={"sog": [9, 10]})
        out = self.tick(1900, break_page)
        self.assertTrue(api.LIVE["intermission"])
        self.assertEqual(sum("⛔" in m for m in out), 2)
        self.assertEqual({p["who"]: p["mine"] for p in api.LIVE["pens"]},
                         {"Девин Броссо": True, "Евгений Дадонов": False})
        self.assertEqual(self.tick(1920, break_page), [])
        self.tick(3000, express(code="2st-period", period=2, pens=pens))
        self.assertFalse(api.LIVE["intermission"])
        self.assertEqual(self.tick(3010, break_page), [])
        self.assertEqual(api.LIVE["period"], 2)

    def test_live_after_three_hours(self):
        self.tick(10)
        self.tick(8750, express(OUR, THEIR, code="3st-period", period=3))
        self.tick(10801, express(OUR, THEIR, code="overtime", period=4))
        self.assertEqual((api.LIVE["d"], api.LIVE["period"]), (DAY, 4))
        self.assertFalse(api.LIVE["fin"])
        self.assertNotIn(DAY, api.load("finals"))

    def test_national_goal_after_midnight_keeps_original_game_date(self):
        rec = dict(GAME, home=True, o="Казахстан")
        before = api.board_state("3-й период", 0, 0)
        after = api.board_state("Овертайм", 1, 0)
        after.update(score_only=False, goals=[dict(t=3670, p=4, who="Егор Сурин", home=True, ast=[], h=1, a=0)])
        with patch.object(api, "nat_calendar", return_value={DAY: rec}), patch.object(api, "team_sources") as read, \
                patch.object(api, "push_team", return_value=[]) as notify:
            read.return_value = rec, before, None, {}
            api.team_tick("nat", KICK + 8950)
            read.return_value = rec, after, None, {}
            self.assertTrue(api.team_tick("nat", KICK + 9050))
            self.assertEqual(read.call_args.args[1], DAY)
            self.assertEqual(notify.call_args.kwargs.get("goal"), (DAY, 1, 0))
            self.assertEqual((api.NATL["d"], api.NATL["period"]), (DAY, 4))
            self.assertNotIn("2026-12-17t-nat", api.load("sent"))

    def test_farm_after_midnight_even_on_restart(self):
        rec = dict(GAME, o="Звезда")
        board = api.board_state("Овертайм", 0, 0)
        with patch.object(api, "season_team", return_value={DAY: dict(o="Звезда", msk="19:30")}), \
                patch.object(api, "team_sources") as read, patch.object(api, "farm_tg_lineup", return_value=[]), \
                patch.object(api, "push_team", return_value=[]) as notify, patch.object(api, "sal_priority", return_value=False):
            for key in ("toros", "tolpar"):
                with self.subTest(key=key):
                    read.return_value = rec, board, None, {}
                    self.assertTrue(api.team_tick(key, KICK + 9050))
                    self.assertEqual(read.call_args.args[:2], (key, DAY))
                    self.assertEqual(api.TL[key]["d"], DAY)
                    read.return_value = None, None, None, {}
                    self.assertTrue(api.team_tick(key, KICK + 9080))
                    self.assertTrue(api.TL[key]["wait"])
                    read.return_value = rec, api.board_state("Овертайм завершён", 0, 1), None, {}
                    self.assertFalse(api.team_tick(key, KICK + 9190))
                    self.assertEqual(api.load("tfin")[key + "|" + DAY]["us"], 1)
                    self.assertEqual(notify.call_args.kwargs["kind"], "final")
                    self.assertNotIn("2026-12-17t-" + key, api.load("sent"))

    def test_reserve_final_once(self):
        early = api.board_state("3-й период", 0, 1)
        final = api.board_state("Матч завершён", 0, 1)
        self.tick(5)
        self.tick(7000, reserve=early)
        with patch.object(api, "final_whistle") as finish:
            self.tick(8100, reserve=final)
            self.tick(8120, reserve=final)
            self.tick(8130, express(period=1))
            protocol = express(OUR, period=3, code="finished", stats={"sog": [27, 26]})
            with patch.object(api, "period_final") as summary:
                self.tick(8150, protocol)
                self.tick(8160, protocol)
                self.assertEqual(summary.call_count, 1)
            self.assertEqual(finish.call_count, 1)
            self.assertEqual(finish.call_args.args[2:4], (1, 0))
        self.assertTrue(api.LIVE["fin"])
        self.assertEqual(self.score(), (1, 0))


if __name__ == "__main__":
    unittest.main()
