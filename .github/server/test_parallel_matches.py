"""Одновременные матчи. Временные хранилища, локальные протоколы и имитация Telegram."""
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from itertools import count
from unittest.mock import patch

with tempfile.TemporaryDirectory() as data, patch.dict(os.environ, ZV_DATA=data, BOT_TOKEN="offline"):
    import api


real_moves = api.moves_data
real_team_sources = api.team_sources
DAY = "2026-12-16"
KO = api.ko_at(DAY, "17:00")


class ParallelMatches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls, ids = [], count(1)
        self.blocked = set()
        self.games = {k: {DAY: dict(kickoff=KO, home=True, o=opp)} for k, opp in (
            ("sal", "Ак Барс"), ("toros", "Звезда"), ("tolpar", "Молот"), ("nat", "Казахстан"))}
        tl = {k: {"on": False} for k in api.TEAMS}

        def telegram(method, **payload):
            self.calls.append((method, payload))
            if payload["chat_id"] in self.blocked:
                return {"ok": False, "error_code": 403, "description": "Forbidden"}
            return {"ok": True, "result": {"message_id": next(ids)}}

        def mock(obj, key, *args, **kw):
            item = patch.object(obj, key, *args, **kw)
            result = item.start()
            self.addCleanup(item.stop)
            return result

        mock(api, "DATA", tmp.name)
        mock(api, "TOKEN", "offline")
        mock(api, "tg", side_effect=telegram)
        mock(api, "bot_name", return_value="offline_bot")
        mock(api, "owner_id", return_value=None)
        mock(api, "configured_owner", return_value=None)
        mock(api.time, "sleep")
        network = mock(api.urllib.request, "urlopen", side_effect=AssertionError("Внешний запрос"))
        self.addCleanup(network.assert_not_called)
        mock(api, "calendar", return_value=self.games["sal"])
        mock(api, "nat_calendar", return_value=self.games["nat"])
        mock(api, "chat_cal", side_effect=self.games.get)
        mock(api, "LIVE", {})
        mock(api, "TL", tl)
        mock(api, "NATL", tl["nat"])
        mock(api, "CHAT_SEEN", {})
        mock(api, "CHAT_LAST", {})
        mock(api, "_t_next", {})
        mock(api, "BOTLOG", [])
        mock(api, "_cache", {})
        mock(api, "our_surnames", return_value=set())
        mock(api, "farm_tg_lineup", return_value=None)
        self.sources = mock(api, "team_sources")
        self.moves = mock(api, "moves_data", return_value=None)
        self.subs = api.load("subs")
        api.load("groups").update({"-10": {"on": True}, "-11": {"on": False}})

    def recipients(self):
        self.assertTrue(all(method == "sendMessage" for method, _ in self.calls))
        return sorted(m["chat_id"] for _, m in self.calls)

    def tick(self, team, sec, board, feed=None, **info):
        self.sources.return_value = self.games[team][DAY], board, feed, info
        api.team_tick(team, KO + sec)

    def test_old_national_settings_only_refresh_club_menu(self):
        old = dict(on=True, m_nat="all", events_nat=["goal"], events_toros=["pen"], events_tolpar=["final"])
        self.subs["1"] = old.copy()
        chat = {"id": 1, "type": "private"}
        for cmd in ("/settings", "/nat", "/check"):
            view = api.bot_update({"message": {"chat": chat, "text": cmd}})
            self.assertNotIn("nt|nat", str(view))
            self.assertNotIn("Сборн", str(view))
            self.assertNotIn("Россия", str(view))
        for btn in ("all", "events", "goal.1", "off"):
            api.notify_callback({"id": "q", "from": chat, "data": "nt|nat|" + btn,
                                 "message": {"message_id": 22, "chat": chat}})
            method, msg = self.calls[-1]
            self.assertEqual(method, "editMessageText")
            self.assertNotIn("nt|nat", str(msg))
            self.assertIn("nt|tolpar|events", str(msg))
            self.assertEqual(self.subs["1"], old)

    def test_national_team_during_priority_with_individual_settings_and_group(self):
        self.subs.update({
            "1": dict(on=True, events_nat=["goal"]),
            "2": dict(on=True, m_nat="fin"),
            "3": dict(on=True, m_nat="off"),
            "4": dict(on=False, events_nat=["goal", "start", "final"]),
            "5": dict(on=True, events_nat=["pen", "period", "recap"]),
        })
        self.assertTrue(api.sal_priority(KO + 5))
        board = dict(api.board_state("1-й период", 0, 0), score_only=False)
        self.tick("nat", 5, board)
        board.update(a=1, goals=[dict(t=80, p=1, home=False, who="Иванов", ast=["Петров"], h=0, a=1)])
        self.tick("nat", 82, board)
        self.tick("nat", 90, board)
        board.update(code="break_first", pens=[dict(t=95, home=True, who="Орлов", why="Подножка", min=2)])
        self.tick("nat", 1300, board)
        board.update(code="finished", period=3)
        self.tick("nat", 6800, board)
        self.assertEqual(self.calls, [])
        self.assertEqual(api.BOTLOG, [])
        self.assertFalse(api.load("goal_notices"))
        self.assertTrue(api.TL["nat"]["fin"])
        self.assertNotIn("nat", api.chat_tabs(KO + 6800))

    def test_blocked_person_and_group_are_skipped_on_next_match(self):
        self.games["sal"].clear()
        self.subs.update({"1": dict(on=True), "2": dict(on=True), "3": dict(on=False)})
        self.blocked.update({1, -10})
        api.push("Начало матча", kind="start")
        self.assertEqual(self.recipients(), [-10, 1, 2])
        self.assertFalse(self.subs["1"]["on"])
        self.assertFalse(api.load("groups")["-10"]["on"])
        self.calls.clear()
        api._cache.clear()
        for key in ("toros", "tolpar", "nat"):
            api.push_team(key, "Итог", kind="final")
        self.assertEqual(self.recipients(), [2, 2])

    def test_new_assist_edits_only_original_still_subscribed_recipients(self):
        self.games["sal"].clear()
        self.subs.update({"1": dict(on=True, events_toros=["goal"]),
                          "2": dict(on=True, events_toros=["goal"]),
                          "3": dict(on=True, m_toros="off"),
                          "4": dict(on=True, events_toros=["goal"])})
        goal = dict(t=55, p=1, home=True, who="Иванов", ast=[], h=1, a=0)
        board = dict(api.board_state("1-й период", 1, 0), score_only=False, goals=[goal])
        self.tick("toros", 60, board)
        original = api.load("goal_notices")[api._notice_key("toros", DAY, 1, 0)]["sent"]
        self.assertEqual(set(original), {"1", "2", "4"})
        target = original["2"][0]
        self.calls.clear()
        api.event_setting("1", "toros", "goal", False)
        api.event_setting("3", "toros", "goal", True)
        api.set_sub("4", False)
        api.load("groups")["-10"]["on"] = False
        goal["ast"] = ["Петров"]
        self.tick("toros", 90, board)
        self.tick("toros", 100, board)
        self.assertEqual([(method, m["chat_id"], m["message_id"]) for method, m in self.calls],
                         [("editMessageText", 2, target)])
        self.assertIn("Петров", self.calls[0][1]["text"])

    def penalties(self, team, sec, rows):
        board = dict(api.board_state("1-й период", 0, 0), score_only=False)
        if team == "nat":
            self.tick(team, sec, dict(board, pens=rows))
        else:
            self.tick(team, sec, board, dict(comp={"A": [], "B": []}, goals=[], pens=rows))

    def test_penalty_name_update_survives_restart_without_losing_double_penalties(self):
        self.games["sal"].clear()
        api.load("groups").clear()
        self.subs["1"] = dict(on=True, events_nat=["pen"], events_toros=["pen"], events_tolpar=["pen"])
        for team in api.CHAT_FARM:
            with self.subTest(team=team):
                self.calls.clear()
                p = dict(t=80, team=api.CLUBS[team], home=True, who="", served="", min=2, why="Подножка")
                self.penalties(team, 100, [p])
                self.assertEqual(self.recipients(), [1])
                api._cache.pop("sent")
                named = dict(p, who="Иванов")
                self.penalties(team, 110, [named])
                self.penalties(team, 120, [p])
                self.penalties(team, 130, [named])
                self.assertEqual(self.recipients(), [1])
                self.assertEqual(api.TL[team]["pens"][0]["who"], "Иванов")
                more = [named, dict(named, min=10), dict(named, who="Петров"),
                        dict(named, home=False, team="Соперник")]
                self.penalties(team, 140, more)
                self.penalties(team, 150, list(reversed(more)))
                self.assertEqual(self.recipients(), [1] * 4)
                self.assertEqual(len(api.TL[team]["pens"]), 4)

    def test_farm_penalty_before_siren_and_name_after_are_one_event(self):
        self.subs["1"] = dict(on=True, events_toros=["pen"], events_tolpar=["pen"])
        p = dict(t=40, home=True, who="", served="", min=2, why="Подножка")
        for team in api.CHAT_FARM:
            self.penalties(team, 50, [dict(p, team=api.CLUBS[team])])
        api.LIVE.update(d=DAY, fin=True)
        api._cache.pop("sent")
        for team in api.CHAT_FARM:
            self.penalties(team, 90, [dict(p, team=api.CLUBS[team], who="Иванов")])
            self.assertEqual(api.chat_lv(team, DAY)["pens"][0]["who"], "Иванов")
        self.assertEqual(self.calls, [])

    def test_legacy_penalty_keys_across_release(self):
        penalty = dict(t=51, mine=True, who="Иванов", min=2, why="Задержка")
        for national, state in ((True, {"pen_keys": ["51|True|2|"]}), (False, {"pens": ["51||1"]})):
            self.assertEqual(list(api._new_penalties(state, [penalty], national)), [])
            self.assertEqual(list(api._new_penalties(state, [penalty], national)), [])

    def test_parallel_chats_remain_writable_without_farm_notifications(self):
        self.subs["1"] = dict(on=True)
        for i, team in enumerate(("sal", "toros", "tolpar")):
            room = api.chat_room(team, DAY)
            for uid, text, reply in (("1", "Игра " + team, 0), ("2", "Ответ " + team, 1)):
                code, _ = api.chat_send({"id": uid}, dict(d=room, tx=text, re=reply), KO + 10*i + int(uid))
                self.assertEqual(code, 200)
            state = api.chat_state(room, uid="1", now=KO + 30)
            self.assertEqual((state["d"], state["k"], state["def"], state["open"]), (room, team, "sal", True))
            self.assertEqual([m["tx"] for m in state["msgs"]], ["Игра " + team, "Ответ " + team])
        self.assertEqual(self.recipients(), [1])
        self.assertIn("Салавата", self.calls[0][1]["text"])
        self.calls.clear()
        api.LIVE.update(d=DAY, fin=True)
        api.event_setting("1", "tolpar", "chatinv", False)
        for team in api.CHAT_FARM:
            room = api.chat_room(team, DAY)
            code, _ = api.chat_send({"id": "3"}, dict(d=room, tx="Обсуждение", re=1),
                                    KO + (40 if team == "toros" else 50))
            self.assertEqual(code, 200)
        self.assertEqual(self.recipients(), [1])
        button = self.calls[0][1]["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(button["web_app"]["url"], api.APP + "/#chat-toros-" + DAY)

    def test_owner_pauses_only_one_farm_chat(self):
        self.games["sal"].clear()
        self.subs["1"] = dict(on=True)
        api.load("control")["chats"] = {"toros": False}
        api.chat_invite_tick(KO - 2400)
        self.assertEqual(self.recipients(), [1])
        self.assertIn("Толпара", self.calls[0][1]["text"])
        for key, status in (("toros", 409), ("tolpar", 200)):
            room = api.chat_room(key, DAY)
            self.assertEqual(api.chat_send({"id": "2"}, dict(d=room, tx="Начинаем"), KO - 2300)[0], status)
        api.load("control")["chats"]["toros"] = True
        api.chat_invite_tick(KO - 2250)
        api.chat_invite_tick(KO - 2200)
        self.assertEqual(self.recipients(), [1, 1])
        self.assertIn("Тороса", self.calls[-1][1]["text"])

    def test_farm_lineup_selection_and_wait_for_league(self):
        self.subs.update({"1": dict(on=True, events_toros=["lineup"], events_tolpar=[]),
                          "2": dict(on=True, events_toros=[], events_tolpar=["lineup"]),
                          "3": dict(on=True, m_toros="fin", m_tolpar="fin")})
        self.games["toros"][DAY].update(home=False, kickoff=KO + 300)
        self.games["tolpar"][DAY]["kickoff"] = KO + 1800
        board = dict(code="not-started", ko=None, period=0, goals=[], pens=[])
        feed = dict(comp={"A": ["Первый"], "B": ["Второй"]}, goals=[], pens=[])
        self.tick("toros", -620, board, feed)
        self.assertFalse(self.calls)
        for names in feed["comp"].values():
            names.extend("Игрок " + str(i) for i in range(11))
        with patch.object(api.farm_card, "render", return_value=None):
            self.tick("toros", -600, board, feed)
        self.tick("toros", -300, board, feed)
        self.assertEqual(self.recipients(), [1])
        self.assertIn("Второй", self.calls[0][1]["text"])
        self.assertNotIn("Первый", self.calls[0][1]["text"])
        self.calls.clear()
        self.tick("tolpar", 20, board, feed)
        api.LIVE.update(d=DAY, fin=True)
        self.tick("tolpar", 90, board, feed)
        self.assertEqual(self.calls, [])

    def test_farm_lineup_photos_from_league_and_restart(self):
        self.subs.update({"1": dict(on=True, events_toros=["lineup"], events_tolpar=[]),
                          "2": dict(on=True, events_toros=[], events_tolpar=["lineup"]),
                          "3": dict(on=False, events_toros=["lineup"])})
        board = dict(code="not-started", ko=None, period=0, goals=[], pens=[])
        for key, fixture, side, size, goalie, shirt, chat in (
                ("toros", "vhl-online-904444", "B", 22, "Илья Елин", 1, 1),
                ("tolpar", "mhl-text-903455", "A", 21, "Михаил Поваров", 30, 2)):
            with gzip.open(Path(__file__).parent / "fixtures" / (fixture + ".html.gz"), "rt") as f:
                feed = api.online_parse(f.read())
            feed.update(goals=[], pens=[])
            self.assertEqual(len(feed["comp"][side]), size)
            self.assertEqual(feed["shirts"][side][goalie], shirt)
            self.assertEqual(feed["units"][side][goalie], "Вратари")
            self.assertEqual(len(set(feed["units"][side].values())), 5)
            rec = self.games[key][DAY]
            rec["home"] = side == "A"
            self.tick(key, -1200, board, feed)
            self.assertEqual(len(self.calls), 1)
            method, msg = self.calls.pop()
            self.assertEqual((method, msg["chat_id"], msg["disable_notification"]), ("sendPhoto", chat, True))
            self.assertIn(api.team_teams(key, rec), msg["caption"])
            self.assertTrue(msg["photo"].startswith(b"\x89PNG"))
            self.assertNotIn("_card", msg)
            # Авария после квитанции, до сохранения общей отметки о составе.
            api._cache.pop("delivery_runs")
            api.load("sent")[DAY + "t-" + key].pop("lineup")
            self.tick(key, -1150, board, feed)
            self.assertFalse(self.calls)

    @staticmethod
    def league_page(key):
        name = "vhl-lineup-904500" if key == "toros" else "mhl-lineup-903518"
        with gzip.open(Path(__file__).parent / "fixtures" / (name + ".html.gz"), "rt") as f:
            return f.read()

    def test_club_cards_from_real_league_pages(self):
        from PIL import Image
        from io import BytesIO
        self.subs.update({"1": dict(on=True, events_toros=["lineup"], events_tolpar=["lineup"]),
                          "2": dict(on=True, m_toros="all", m_tolpar="all")})
        for key, side, date, clock, opponent, group, goalies, panel in (
                ("toros", "A", "2026-12-22", "19:00", "Нефтяник", [7, 25, 79], [33, 31], (225, 238, 255)),
                ("tolpar", "B", "2026-12-19", "13:00", "Мамонты Югры", [17, 71, 72, 78], [30, 94], (220, 239, 237))):
            ko = api.ko_at(date, clock, api.UFA)
            rec = dict(o=opponent, home=side == "A", kickoff=ko)
            page = self.league_page(key)
            with patch.object(api, "online_id", return_value="fixture"), patch.object(api, "page_cached", return_value=page):
                self.assertIsNone(api.online_feed(key, DAY, ko-1800))
                feed = api.online_feed(key, date, ko-1800)
            roster = feed["comp"][side]
            numbers = feed["shirts"][side]
            g, f, d = api.farm_card.formation(roster, feed, side)
            self.assertEqual([numbers[n] for n in g], goalies)
            self.assertEqual([numbers[n] for n in f[3]], group)
            self.assertEqual([len(r) for r in d], [2, 2, 2, 1])
            self.assertEqual(len(roster), 18 + len(group))
            self.assertCountEqual(g + sum(f + d, []), roster)
            if key == "tolpar":
                self.assertEqual((numbers["Егор Плотников"], numbers["Дмитрий Плотников"]), (95, 22))
                self.assertEqual(feed["caps"][side]["Даниил Заец"], "К")
            # Не та сторона, затем правильная пара и повторное чтение.
            with patch.object(api, "season_team", return_value={date: rec}), \
                    patch.object(api, "read_sources", return_value={"лига": feed}), \
                    patch.object(api, "team_sources", real_team_sources):
                rec["home"] = not rec["home"]
                api.team_tick(key, ko-2100)
                self.assertFalse(self.calls)
                rec["home"] = not rec["home"]
                for elapsed in (1800, 1740, 500):
                    api.team_tick(key, ko-elapsed)
            self.assertEqual(len(self.calls), 1)
            method, msg = self.calls.pop()
            self.assertEqual((method, msg["chat_id"], msg["disable_notification"]), ("sendPhoto", 1, True))
            self.assertIn(clock, msg["caption"])
            self.assertIn(api.team_teams(key, rec), msg["caption"])
            with Image.open(BytesIO(msg["photo"])) as image:
                self.assertEqual((image.format, image.size), ("PNG", (1080, 1596)))
                self.assertEqual(image.getpixel((2, 1100)), panel)
                self.assertNotEqual(image.getpixel((2, 1510)), image.getpixel((2, 800)))

    def test_early_club_list_waits_for_league_and_next_day_gets_one_more_card(self):
        self.subs["1"] = dict(on=True, events_toros=["lineup"])
        feed = api.online_parse(self.league_page("toros"))
        api.farm_tg_lineup.return_value = feed["comp"]["A"]
        self.games["toros"][DAY].update(o="Нефтяник", kickoff=None)
        self.tick("toros", -3600, None, feed)
        self.games["toros"][DAY].update(kickoff=KO)
        self.tick("toros", -3200, None)
        self.tick("toros", -3100, None, dict(feed, roles={}))
        self.assertFalse(self.calls)
        self.tick("toros", -1800, None, feed)
        self.tick("toros", -240, None)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Заявка ВХЛ", self.calls[0][1]["caption"])
        api._cache.pop("sent")
        api._cache.pop("delivery_runs")
        self.tick("toros", -60, None, feed)
        self.games["toros"][DAY].update(kickoff=KO+86400)
        for sec in (86099, 86100, 86200):
            self.tick("toros", sec, None)
        self.assertEqual([m for m, _ in self.calls], ["sendPhoto", "sendPhoto"])
        self.assertIn("Канал клуба", self.calls[-1][1]["caption"])

    def test_lineup_timeout_and_restart_do_not_retry_or_expand_audience(self):
        self.subs["1"] = dict(on=True, events_toros=["lineup"])
        feed = api.online_parse(self.league_page("toros"))
        jobkey = "toros|" + DAY + "|lineup"
        def lost_response(method, **kw):
            self.assertEqual(method, "sendPhoto")
            self.assertIn("1", api.load("delivery_runs")[jobkey]["attempts"])
            raise TimeoutError("обрыв до отметки об ответе")
        with patch.object(api, "tg", side_effect=lost_response) as send:
            self.tick("toros", -1800, None, feed)
            self.assertEqual(send.call_count, 1)
        api._cache.pop("delivery_runs")
        self.subs["2"] = dict(on=True, events_toros=["lineup"])
        self.tick("toros", -1700, None, feed)
        self.assertTrue(api.load("delivery_runs")[jobkey]["done"])
        self.assertFalse(self.calls)

    def test_farm_card_never_catches_up_after_start(self):
        self.subs["1"] = dict(on=True, events_toros=["lineup"], events_tolpar=["lineup"])
        self.games["sal"].clear()
        self.tick("toros", 0, None, api.online_parse(self.league_page("toros")))
        self.tick("toros", 60, None, api.online_parse(self.league_page("toros")))
        feed = api.online_parse(self.league_page("tolpar"))
        self.tick("tolpar", -120, None, dict(feed, board={"period": 1}))
        self.tick("tolpar", -60, None, feed)
        self.assertFalse(self.calls)

    def test_farm_loop_reads_both_teams_once_per_match_after_restart(self):
        # Два последовательных обхода в час перед матчем и запуск с дисковыми квитанциями.
        self.subs["1"] = dict(on=True, events_toros=["lineup"], events_tolpar=["lineup"])
        self.subs["2"] = dict(on=True, events_toros=[], events_tolpar=["lineup"])
        self.games["tolpar"][DAY].update(home=False, o="Мамонты Югры")
        self.games["toros"][DAY].update(o="Нефтяник")
        feeds = {k: api.online_parse(self.league_page(k)) for k in api.CHAT_FARM}
        self.sources.side_effect = lambda k, d, *_: (self.games[k][d], None, feeds[k], {})
        with patch.object(api.time, "time", return_value=KO-1500), patch.object(api, "moves_tick"), \
                patch.object(api, "team_sched"), patch.object(api, "chat_invite_tick"), \
                patch.object(api.owner_center, "WAKE_FARM") as wake:
            wake.wait.side_effect = [None, StopIteration(), StopIteration()]
            with self.assertRaises(StopIteration):
                api.nat_loop()
            api._cache.pop("sent")
            api._cache.pop("delivery_runs")
            with self.assertRaises(StopIteration):
                api.nat_loop()
        self.assertCountEqual([(m, p["chat_id"], p["caption"].splitlines()[0]) for m, p in self.calls],
                              [("sendPhoto", 1, "📋 Торос — Нефтяник"), ("sendPhoto", 1, "📋 Мамонты Югры — Толпар"),
                               ("sendPhoto", 2, "📋 Мамонты Югры — Толпар")])

    def test_only_explicit_lineup_gets_one_silent_photo_during_salavat(self):
        self.subs.update({"1": dict(on=True, events_toros=["lineup", "start"], events_tolpar=["start"]),
                          "2": dict(on=True, events_tolpar=["lineup"], events_toros=["goal"]),
                          "3": dict(on=True, m_toros="all", m_tolpar="all"),
                          "4": dict(on=False, events_toros=["lineup"], events_tolpar=["lineup"])})
        api.LIVE.update(d=DAY, period=2, kickoff=KO)
        self.assertTrue(api.sal_priority(KO+300))
        for key, who in (("toros", 1), ("tolpar", 2)):
            self.games[key][DAY].update(kickoff=KO+3000, home=key == "toros",
                                        o="Нефтяник" if key == "toros" else "Мамонты Югры")
            feed = api.online_parse(self.league_page(key))
            self.tick(key, 300, None, feed)
            self.assertEqual(len(self.calls), 1)
            api._cache.pop("sent")
            api._cache.pop("delivery_runs")
            self.tick(key, 360, None, feed)
            self.assertEqual(len(self.calls), 1)
            method, payload = self.calls.pop()
            self.assertEqual((method, payload["chat_id"], payload["disable_notification"]), ("sendPhoto", who, True))
            self.assertIn(api.team_teams(key, self.games[key][DAY]), payload["caption"])
        api.LIVE.update(fin=True)
        for key in api.CHAT_FARM:
            self.tick(key, 420, None, api.online_parse(self.league_page(key)))
        self.assertFalse(self.calls)

    def test_farm_photo_result_and_fallback(self):
        card = dict(photo=b"png", caption="Карточка")
        with patch.object(api, "tg", return_value=dict(ok=True, result={"photo": [{"file_id": "saved"}]})) as send:
            for i in range(2):
                api._notify(i, "Текст", True, None, {"_card": card})
            self.assertEqual([c.kwargs["photo"] for c in send.call_args_list], [b"png", "saved"])
        for answer in (None, {"error_code": 403}, {"error_code": 502}, {"error_code": 400}):
            with patch.object(api, "tg", return_value=answer) as send:
                api._notify(1, "Текст", True, None, {"_card": card})
                methods = [c.args[0] for c in send.call_args_list]
                self.assertEqual(methods, ["sendPhoto", "sendMessage"] if answer == {"error_code": 400} else ["sendPhoto"])

    def test_farm_full_digest_includes_replacement_goalie_without_old_push(self):
        elin, nab, both = "илья елин", "артем набиев", "алан шайхлисламов"
        page = Path(api.DATA) / "farm.html"
        data = dict(RAW=[[1, "Артём Набиев", "F", 19]], GAMES=[dict(d=DAY, gk=["Семён Вязовой"])],
                    TOROS_F=[["Артём Набиев", 79, 11, 1, 1, 2], ["Алан Шайхлисламов", 91, 6, 1, 0, 1]],
                    TOROS_G=[["Илья Елин", 1, 10]], TOLPAR=[["Алан Шайхлисламов", 91, "F", 15, 11, 10, 21]])
        proof = dict(toros={elin: [10, None, None, "2026-12-20", "ЦСК ВВС", None, None, "52:17"],
                            nab: [11, 1, 1, "2026-12-20", "ЦСК ВВС", 0, 0, "13:46"],
                            both: [6, 1, 0, "2026-12-13", "СКА-ВМФ", 0, 0, "15:35"]},
                     tolpar={both: [15, 11, 10, "2026-11-23", "Локо-76", 0, 1, "22:10"]})

        def read():
            page.write_text("".join("const %s=%s;\n" % (k, json.dumps(v, ensure_ascii=False))
                                    for k, v in dict(data, FARM_CHECK=proof).items()), encoding="utf8")
            with patch.object(api, "PAGE", page), patch.object(api, "_mv", {"m": None}):
                return real_moves()

        self.subs.update({"1": dict(on=True), "2": dict(on=True, fd=False, fav=["Илья Елин"]),
                          "3": dict(on=True, fd=False, fav=["Артём Набиев"]), "4": dict(on=False)})
        self.moves.return_value = read()
        when = KO - 86400
        api.moves_tick(when)
        proof["sal"] = {elin: 1, nab: 19, both: 5}
        self.moves.return_value = current = read()
        self.assertEqual(current["sal"][elin], 1)
        api.moves_tick(when)
        self.assertFalse(self.calls)  # включение Елина само по себе не новое событие
        state = api.load("moves")
        state["snap"]["toros"][elin] = 9
        proof["tolpar"][both][0] = 14
        self.moves.return_value = read()
        api.moves_tick(when)
        self.assertFalse(self.calls)  # не рассылаем частично проверенную сводку
        self.assertEqual(state["snap"]["toros"][elin], 9)
        self.moves.return_value = current
        with patch.object(api, "farm_message", wraps=api.farm_message) as messages:
            api.moves_tick(when)
            self.assertEqual(len(messages.call_args_list[0].args[1]), 4)
            self.assertEqual(messages.call_args_list[1].args[1], (("toros", elin),))
        self.assertEqual(sorted(m["chat_id"] for _, m in self.calls), [1, 2])
        for method, payload in self.calls:
            self.assertEqual(method, "sendPhoto")
            self.assertTrue(payload["disable_notification"])
            self.assertTrue(payload["photo"].startswith(b"\x89PNG"))
            self.assertEqual("Мои игроки" in payload["caption"], payload["chat_id"] == 2)
        self.calls.clear()
        api._cache.pop("delivery_runs")
        state["snap"]["toros"][elin] = 9
        api.moves_tick(when)
        self.assertFalse(self.calls)

    def test_farm_lineups_stats_and_favourites_no_catchup_after_siren(self):
        players = ["Иван Первый", "Иван Второй", "Иван Третий"]
        a, b, c = keys = [api.nk(n) for n in players]
        self.subs.update({"1": dict(on=True), "2": dict(on=True, mv=False, fd=False, fav=players)})
        data = dict(played=[], inj={}, sal={k: 1 for k in keys}, names=dict(zip(keys, players)),
                    farm={"toros": {a: dict(name=players[0], gp=3, pts=2, proof=[3, 1, 1, DAY, "Звезда", 0, 1, "9:01"])},
                          "tolpar": {b: dict(name=players[1], gp=4, pts=3, proof=[4, 1, 2, DAY, "Молот", 0, 0, "15:03"])}})
        data["confirmed"] = data["sal"]
        self.moves.return_value = data
        state = api.load("moves")
        state.update(sal="2026-12-06", last={a: "sal", b: "tolpar", c: "sal"},
                     snap={"toros": {a: 2}, "tolpar": {b: 3}}, snapp={"toros": {a: 1}, "tolpar": {b: 3}})
        api.farm_lineup("toros", DAY, self.games["toros"][DAY], [players[2]], KO + 1)
        api.moves_tick(KO + 10)
        self.assertEqual(state["last"], {a: "toros", b: "tolpar", c: "toros"})
        self.assertEqual(state["snap"], {"toros": {a: 3}, "tolpar": {b: 4}})
        self.assertEqual(self.calls, [])
        api.LIVE.update(d=DAY, fin=True)
        api._cache.pop("moves")
        api.moves_tick(KO + 60)
        self.assertEqual(self.calls, [])
        data["farm"]["tolpar"][b].update(gp=5, pts=4, proof=[5, 2, 2, DAY, "Молот", 1, 0, "17:03"])
        with patch.object(api.farm_card, "render", return_value=None):
            api.moves_tick(KO + 90)
        self.assertEqual(self.recipients(), [1, 2])
        for _, msg in self.calls:
            self.assertIn(players[1], msg["text"])
            self.assertIn("за матч 1+0\n  Сезон — 5 матчей, 4 очка (2+2)", msg["text"])
            self.assertEqual(players[0] in msg["text"], msg["chat_id"] == 1)  # полная или только новое в избранном

    def test_backup_score_and_correction_are_not_replayed_after_restart(self):
        self.subs.update({"1": dict(on=True, events_toros=["goal"]), "2": dict(on=True, m_toros="fin"),
                          "3": dict(on=True, m_toros="off"), "4": dict(on=False)})
        for sec, h in [(5, 0), (20, 1), (40, 0), (60, 1)]:
            self.tick("toros", sec, api.board_state("1-й период", h, 0), sync="agree", correction=sec == 40)
        self.assertEqual(self.calls, [])
        self.assertEqual(api.chat_lv("toros", DAY)["us"], 0)
        # Одно табло после отмены не возвращает шайбу. Новый эпизод подтверждён ВХЛ.
        goal = dict(t=72, h=1, a=0, home=True, team="Торос", who="Иванов", ast=[])
        self.tick("toros", 80, dict(api.board_state("1-й период", 1, 0), score_only=False),
                  dict(comp={"A": [], "B": []}, goals=[goal], pens=[]), source="ВХЛ")
        self.assertEqual(self.calls, [])
        self.assertEqual(api.chat_lv("toros", DAY)["us"], 1)
        api.LIVE.update(d=DAY, fin=True)
        api._cache.pop("sent")
        self.tick("toros", 95, api.board_state("1-й период", 1, 0), sync="agree")
        self.assertEqual(self.calls, [])
        self.tick("toros", 110, api.board_state("1-й период", 1, 1), sync="agree")
        self.tick("toros", 120, api.board_state("1-й период", 1, 1), sync="agree")
        self.assertEqual(self.recipients(), [1])
        self.assertIn("1:1", self.calls[0][1]["text"])
        self.calls.clear()
        self.tick("toros", 7200, api.board_state("завершён", 1, 2), sync="agree")
        self.assertEqual(self.recipients(), [2])

    def test_farm_recap_and_final_survive_lost_reply_and_restart(self):
        self.games["sal"].clear()
        self.subs.update({"1": dict(on=True, events_tolpar=["recap", "final"], events_toros=["recap", "final"]),
                          "2": dict(on=True, m_tolpar="fin", m_toros="fin")})
        api.save("subs")
        telegram = api.tg.side_effect

        def lose_reply(method, **payload):
            reply = telegram(method, **payload)
            if payload["chat_id"] == 1 and payload["text"].startswith(marker):
                raise SystemExit("Остановка после отправки до получения ответа")
            return reply

        for team, league, marker in (("tolpar", "МХЛ", "📊"), ("toros", "ВХЛ", "🏁")):
            with self.subTest(team=team, interrupted=marker):
                self.calls.clear()
                goal = dict(t=93, h=1, a=0, home=True, team=api.CLUBS[team], who="Иванов", ast=[])
                feed = dict(comp={"A": [], "B": []}, goals=[goal], pens=[])
                self.tick(team, 100, dict(api.board_state("1-й период", 1, 0), score_only=False), feed, source=league)
                end = dict(api.board_state("Матч завершён", 1, 0), score_only=False)
                with patch.object(api, "tg", side_effect=lose_reply), self.assertRaises(SystemExit):
                    self.tick(team, 7400, end, feed, source=league)
                for sec, source in ((7420, "СЭ"), (7440, league)):
                    api._cache.clear()
                    api.TL[team].clear()
                    self.tick(team, sec, end, feed, source=source)
                self.assertTrue(api.load("sent")[DAY + "t-" + team]["fin"])
                self.assertCountEqual([(m, p["chat_id"], p["text"][0]) for m, p in self.calls],
                                      [("sendMessage", 1, "📊"), ("sendMessage", 1, "🏁"), ("sendMessage", 2, "🏁")])

    def test_overtime_across_ufa_midnight_and_expiry(self):
        kickoff = api.ko_at(DAY, "21:30", api.UFA)
        self.games["sal"][DAY]["kickoff"] = kickoff
        api.LIVE.update(on=True, d=DAY, kickoff=kickoff, period=4, fin=False)
        self.assertTrue(api.sal_priority(kickoff + 3*3600 + 1))
        self.assertFalse(api.sal_priority(kickoff + 6*3600 + 1))
        api.load("finals")[DAY] = dict(us=3, them=2)
        self.assertFalse(api.sal_priority(kickoff + 3*3600 + 2))


if __name__ == "__main__":
    unittest.main()
