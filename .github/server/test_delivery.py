"""Проверки без сети, реального токена и рассылок."""
import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

data = tempfile.TemporaryDirectory()
os.environ.update(ZV_DATA=data.name, BOT_TOKEN="test")
import api



def reply(value):
    return io.BytesIO(json.dumps(value).encode())


class LineupSharing(unittest.TestCase):
    def test_retired_lineup_votes_leave_codes_intact(self):
        h = object.__new__(api.H)
        h.user = lambda: {"id": "test"}
        h.send = lambda status, obj: (status, obj)
        h.body = lambda: {"lineup": {"f": [], "d": []}}
        h.path = "/api/c/votes"
        legacy = {"test": {"f": [[]]}}
        db = {"votes": legacy, "shared": {}}
        with patch.object(api, "load", side_effect=lambda name: db[name]), patch.object(api, "save") as save:
            self.assertEqual(h.do_GET(), (200, {"docs": []}))
            h.path = "/api/d/votes/test"
            self.assertFalse(h.do_GET()[1]["exists"])
            with patch.object(h, "send") as send:
                h.do_PUT()
                self.assertEqual(send.call_args[0][0], 403)
            self.assertEqual(db["votes"], {"test": {"f": [[]]}})
            save.assert_not_called()
            h.path = "/api/d/shared/abc123"
            self.assertEqual(h.do_PUT(), (200, {"ok": True}))
            self.assertTrue(h.do_GET()[1]["exists"])
            save.assert_called_once_with("shared")


class Delivery(unittest.TestCase):
    def test_live_can_pass_waiting_edit_without_losing_the_common_limit(self):
        slots = api.SendSlots()
        with patch.object(api, "time") as clock:
            clock.monotonic.return_value = 1.0
            slots.acquire()

            def during_wait(delay):
                # Правка ещё ждёт разрешённого времени, когда приходят голы.
                self.assertAlmostEqual(delay, 0.04)
                for i in range(1, 25):
                    clock.monotonic.return_value = slots.next_at
                    slots.acquire(True)
                    self.assertAlmostEqual(slots.next_at, 1.0 + (i + 1) * 0.04)
                # 25-й срочный запрос уже в очереди, но теперь ход правки.
                slots.live.append(object())
                clock.monotonic.return_value = slots.next_at

            with patch.object(slots.ready, "wait", side_effect=during_wait) as wait:
                slots.acquire(False)
            wait.assert_called_once()
            self.assertFalse(slots.other)
            self.assertEqual(slots.streak, 0)
            self.assertAlmostEqual(slots.next_at, 2.04)

    def test_priority_for_live_events_only_and_no_replay(self):
        db = {"subs": {"8": {"on": True, "m_toros": "all", "m_tolpar": "all"}},
              "groups": {"-3": {"on": True}}}
        calls = []

        def send(req, timeout):
            params = json.loads(b"".join(req.data))
            self.assertNotIn("_urgent", params)
            calls.append((params["chat_id"], slot.call_args.args[0]))
            return reply({"ok": True, "result": {"message_id": len(calls)}})

        with tempfile.TemporaryDirectory() as tmp, patch.object(api, "DATA", tmp), \
                patch.dict(api._cache, db, clear=True), patch.object(api, "send_slot") as slot, \
                patch.object(api.time, "sleep"), patch.object(api.urllib.request, "urlopen", side_effect=send), \
                patch.object(api, "botlog_add"), patch.object(api, "record_delivery"):
            for team, kind in [("sal", "goal"), ("sal", "pen"), ("toros", "pen"), ("tolpar", "goal"),
                               ("tolpar", "pen"), ("toros", "goal"), ("sal", "start"),
                               ("sal", "period"), ("sal", "final"), ("sal", "recap")]:
                calls.clear()
                for _ in range(2):
                    api.push("Тест", team=team, kind=kind, groups=team == "sal", delivery_key=team + kind)
                urgent = {"goal": 2, "pen": 2, "recap": 0}.get(kind, 1)
                self.assertEqual(calls, [(8, urgent)] + ([(-3, urgent)] if team == "sal" else []))
            api.tg("editMessageText", chat_id=8, message_id=1, text="Правка")
            self.assertEqual(calls[-1], (8, False))

    def test_goals_and_penalties_keep_fifo_ahead_of_period_and_edit(self):
        slots = api.SendSlots()
        slots.next_at = time.monotonic() + 10
        parked = [threading.Event() for _ in range(4)]
        wait = slots.ready.wait
        order = []

        def signal(delay=None):
            count = len(slots.other) + len(slots.live) + len(slots.events)
            parked[count - 1].set()
            return wait(delay)

        def request(name, priority):
            slots.acquire(priority)
            order.append(name)

        with patch.object(slots.ready, "wait", signal), ThreadPoolExecutor(max_workers=4) as pool:
            jobs = []
            try:
                for i, (name, level) in enumerate([("edit", slots.OTHER), ("period", slots.LIVE),
                                                  ("goal", slots.EVENT), ("pen", slots.EVENT)]):
                    jobs.append(pool.submit(request, name, level))
                    self.assertTrue(parked[i].wait(3))
            finally:
                with slots.ready:
                    slots.next_at = 0
                    slots.ready.notify_all()
            for job in jobs:
                job.result(timeout=3)
        self.assertEqual(order, ["goal", "pen", "period", "edit"])
        self.assertFalse(slots.events or slots.live or slots.other)

    def test_period_gets_next_turn_after_eight_goals_and_penalties(self):
        slots = api.SendSlots()
        with patch.object(api, "time") as clock:
            clock.monotonic.return_value = 1.0
            slots.acquire()

            def during_wait(delay):
                for i in range(8):
                    clock.monotonic.return_value = slots.next_at
                    slots.acquire(slots.EVENT)
                    self.assertAlmostEqual(slots.next_at, 1.0 + (i + 2) * 0.04)
                slots.events.append(slots.ticket + 1)
                clock.monotonic.return_value = slots.next_at

            with patch.object(slots.ready, "wait", side_effect=during_wait) as wait:
                slots.acquire(slots.LIVE)
            wait.assert_called_once()
            self.assertEqual(slots.event_streak, 0)
            self.assertAlmostEqual(slots.next_at, 1.4)

    def test_no_second_burst_while_live_queue_is_waiting(self):
        slots = api.SendSlots()
        slots.live.extend((1, 3, 5))
        slots.events.extend((2, 4))
        self.assertIs(slots._next(), slots.events)
        slots.event_streak = 8
        for expected in range(1, 6):
            self.assertEqual(slots._next().popleft(), expected)

    def test_goal_waits_for_own_start_but_another_club_and_recap_are_independent(self):
        sending, release, started = threading.Event(), threading.Event(), threading.Event()
        calls = []

        def send(method, **params):
            if params["text"] == "start":
                sending.set()
                self.assertTrue(release.wait(5))
            calls.append(params["text"])
            return {"ok": True, "result": {"message_id": len(calls)}}

        def goal():
            started.set()
            api.push("goal", team="sal", kind="goal", groups=False)

        with patch.dict(api._cache, {"subs": {"1": {"on": True}}}, clear=True), \
                patch.object(api, "tg", side_effect=send), patch.object(api, "botlog_add"), \
                patch.object(api, "record_delivery"), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(api.push, "start", kind="start", groups=False)
            try:
                self.assertTrue(sending.wait(3))
                second = pool.submit(goal)
                self.assertTrue(started.wait(3))
                api.push_team("toros", "pen", kind="pen")
                api.push("recap", kind="recap", groups=False)
                self.assertEqual(calls, ["pen", "recap"])
            finally:
                release.set()
            first.result(timeout=3)
            second.result(timeout=3)
        self.assertEqual(calls, ["pen", "recap", "start", "goal"])

    def test_goal_restart_after_lost_reply_never_retries_ambiguous_recipient(self):
        calls = []

        def send(req, timeout):
            uid = json.loads(b"".join(req.data))["chat_id"]
            calls.append(uid)
            if uid == 1:
                raise ConnectionResetError()
            return reply({"ok": True, "result": {"message_id": 14}})

        with tempfile.TemporaryDirectory() as tmp, patch.object(api, "DATA", tmp), \
                patch.dict(api._cache, {}, clear=True), patch.object(api, "send_slot") as slot, \
                patch.object(api.urllib.request, "urlopen", side_effect=send):
            api.load("subs").update({"1": {"on": True}, "2": {"on": True}})
            api.save("subs")
            key = "sal|2026-12-28|cancel|1"
            job = api.delivery_begin(key, ["1", "2"])
            api.deliver_once(job, 1, "cancel", False, None, {"_urgent": api.SendSlots.EVENT})
            api._cache.clear()  # До delivery_end процесс потерян, на диске есть первая попытка.
            for _ in range(2):
                api.push("cancel", kind="goal", delivery_key=key, groups=False)
                api._cache.clear()
            self.assertTrue(api.load("delivery_runs")[key]["done"])
            self.assertEqual(calls, [1, 2])
            self.assertEqual([x.args[0] for x in slot.call_args_list], [api.SendSlots.EVENT] * 2)

    def send(self, *answers):
        with patch.object(api.urllib.request, "urlopen", side_effect=answers) as request, \
                patch.object(api.time, "sleep") as sleep, patch.object(api, "send_slot"):
            result = api.tg("sendMessage", chat_id=1, text="тест")
            self.assertEqual(request.call_count, len(answers))
            return result, sleep

    def test_startup_status(self):
        for url, verified in [("https://example.org/api/tg/hook", True), ("https://example.org/old", False)]:
            def telegram(method, **params):
                if method == "getWebhookInfo":
                    return {"ok": True, "result": {"url": url}}
                return {"ok": method != "setMyCommands"}

            with patch.object(api, "tg", side_effect=telegram), patch.object(api, "APP", "https://example.org"), \
                    patch.dict(api.BOT_SETUP, {}, clear=True):
                api.bot_setup()
                self.assertEqual(api.BOT_SETUP["webhook"], verified)
                self.assertFalse(api.BOT_SETUP["commands"])
                self.assertEqual(set(api.BOT_SETUP), {"webhook", "commands", "menu", "checked"})

    def test_limit(self):
        def limit():
            body = reply({"ok": False, "error_code": 429, "parameters": {"retry_after": 2}})
            return urllib.error.HTTPError("https://example.org", 429, "", {}, body)
        result, sleep = self.send(limit(), reply({"ok": True}))
        sleep.assert_called_once_with(2)
        self.assertTrue(result["ok"])
        self.assertFalse(self.send(limit(), limit())[0]["ok"])

    def test_connection_reset(self):
        reset = urllib.error.URLError(ConnectionResetError())
        result, delay = self.send(reset, reply({"ok": True}))
        self.assertTrue(result["ok"])
        delay.assert_called_once_with(0.5)

        def after_body(req, timeout):
            payload = b"".join(req.data)
            self.assertEqual(len(payload), int(req.get_header("Content-length")))
            self.assertEqual(json.loads(payload)["text"], "тест")
            raise ConnectionResetError()

        with patch.object(api.urllib.request, "urlopen", side_effect=after_body) as request:
            self.assertFalse(api.tg("sendMessage", chat_id=1, text="тест")["ok"])
            request.assert_called_once()

    def test_no_duplicates(self):
        self.assertIn("TimeoutError", self.send(TimeoutError())[0]["description"])
        self.assertFalse(self.send(reply({"ok": False, "error_code": 403}))[0]["ok"])
        self.assertTrue(self.send(ConnectionRefusedError(), reply({"ok": True}))[0]["ok"])


class SourceCase(unittest.TestCase):
    def setUp(self):
        sources = patch.object(api, "extra_sources", return_value={})
        sources.start()
        self.addCleanup(sources.stop)


class Scoreboard(SourceCase):
    def test_feed(self):
        d, ko = "2026-12-13", 1797165000
        rec = {"id": "133078", "home": True, "o": "Казахстан", "kickoff": ko}
        board = """<a href="/hockey/L/matchcenter/133078/" class="status-not-started">
          <div class="se-matchcenter-matches__match-status">1-й перерыв</div>
          <div class="se-matchcenter-matches__match-score">1 : 0&nbsp;</div></a>"""
        self.assertIsNone(api.nat_scoreboard(board, "13307"))
        self.assertIsNone(api.nat_scoreboard(board.replace("1-й перерыв", "не начался"), rec["id"]))
        with patch.dict(api._cache, {"sent": {}}), patch.object(api, "nat_calendar", return_value={d: rec}), patch.object(api, "team_match", return_value=rec), \
                patch.object(api, "fetch", return_value=""), patch.object(api, "page_cached", return_value=board) as day, \
                patch.object(api, "push_team") as send:
            api.team_tick("nat", ko + 3300)
            self.assertEqual((api.NATL["us"], api.NATL["them"], api.NATL["period"]), (1, 0, 1))
            self.assertTrue(api.NATL["intermission"] and api.NATL["score_only"])
            send.assert_not_called()
            day.return_value = ""
            api.team_tick("nat", ko + 3320)
            self.assertTrue(api.NATL["wait"])
            self.assertEqual(api.NATL["us"], 1)
            day.return_value = board.replace("1 : 0", "2 : 0").replace("1-й перерыв", "2-й период")
            api.team_tick("nat", ko + 3340)
            api.team_tick("nat", ko + 3360)
            send.assert_called_once()
            day.return_value = board
            api.team_tick("nat", ko + 3370)
            self.assertEqual((api.NATL["period"], api.NATL["us"]), (2, 2))
            send.assert_called_once()
            goals = [dict(t=i*100, p=1, h=i, a=0, home=True, who="", ast=[]) for i in (1, 2)]
            full = dict(code="2st-period", period=2, h=2, a=0, goals=goals, pens=[], x="", ko=ko)
            with patch.object(api, "se_feed", return_value=full):
                api.team_tick("nat", ko + 3380)
                self.assertEqual(len(api.NATL["goals"]), 2)
                send.assert_called_once()


class Federation(SourceCase):
    day = "2026-12-13"
    ko = 1797165000
    page = """<title>Хоккей. Игра номер 3 13 дек 2026: РОССИЯ 25-КАЗАХСТАН (онлайн трансляция)</title>
    <h3 class="e-club_name">РОССИЯ 25</h3>
    <dt class="b-total_score"><h3>1&nbsp;&ndash;&nbsp;0</h3></dt>
    <dd class="b-period_score">2-й период</dd><h3 class="e-club_name">КАЗАХСТАН</h3>
    <li class="b-text_translation_item"><span class="e-event_time">27:11</span> Команда РОССИЯ 25 играет в полном составе</li>
    <li class="b-text_translation_item"><span class="e-event_time">25:11</span>
      Удаление. РОССИЯ 25. <b>7. Джиошвили Максим</b> 2 мин. Подножка</li>
    <li class="b-text_translation_item b-big_round_inside"><span class="e-event_time">11:45</span>
      <h3><b>1</b>—0</h3><span>БОЛ</span><p>Изменение счета: РОССИЯ 25. <b>70. Сурин Егор</b>
      ассистенты: 44. Шарипзянов Дамир, 97. Гусев Никита</p><p>В большинстве.</p></li>
    <li class="b-text_translation_item"><span class="e-event_time">09:46</span>
      Удаление. КАЗАХСТАН. <b>29. Алибек Абзал</b> 2 мин. Задержка соперника клюшкой</li>"""

    def test_details(self):
        league = '<div class="b-feed_matches_item m-now"><img alt="РОССИЯ 25"><img alt="КАЗАХСТАН"><a href="905770.html">'
        with patch.object(api, "fetch", side_effect=[league, self.page]), patch.object(api, "push_team") as send, \
                patch.object(api, "nat_calendar", return_value={self.day: dict(o="Казахстан", kickoff=self.ko)}), \
                patch.object(api, "team_match", return_value=None), \
                patch.dict(api._cache, {"tids": {}, "sent": {}}), patch.dict(api.NATL, {}, clear=True), \
                patch.dict(api._t_try, {}, clear=True), patch.dict(api._t_page, {}, clear=True):
            api.team_tick("nat", self.ko + 3300)
            n = api.NATL
            g = n["goals"][0]
            self.assertEqual((g["t"], g["who"], g["a"], g["strength"]),
                             (705, "Егор Сурин", ["Дамир Шарипзянов", "Никита Гусев"], "БОЛ"))
            self.assertEqual([(p["who"], p["mine"], p["min"], p["why"]) for p in n["pens"]],
                             [("Абзал Алибек", False, 2, "задержка соперника клюшкой"),
                              ("Максим Джиошвили", True, 2, "подножка")])
            self.assertEqual(n["events"], [dict(t=1631, kind="full", mine=True)])
            self.assertEqual(n["fhr"], "905770")
            send.assert_not_called()

    def test_match_and_score(self):
        for day, opponent, page in [("2026-12-12", "Казахстан", self.page), (self.day, "Беларусь", self.page),
                                    (self.day, "Казахстан", self.page.replace("1&nbsp;", "2&nbsp;"))]:
            self.assertIsNone(api.fhr_parse(page, day, opponent, "905770"))

    def test_double_penalty(self):
        extra = self.page[self.page.rindex("<li"):].replace("2 мин. Задержка соперника клюшкой", "10 мин. Дисциплинарный штраф")
        parsed = api.fhr_parse(self.page + extra, self.day, "Казахстан", "905770")
        self.assertEqual([p["min"] for p in parsed["pens"]], [2, 10, 2])



class Resilience(unittest.TestCase):
    def setUp(self):
        isolated = tempfile.TemporaryDirectory()
        self.addCleanup(isolated.cleanup)
        for target in (patch.object(api, "DATA", isolated.name), patch.object(api, "_cache", {}),
                       patch.object(api, "BOTLOG", []), patch.object(api, "TL", {k: {} for k in api.TEAMS}),
                       patch.object(api, "LIVE", {}), patch.object(api, "TOKEN", "dummy"),
                       patch.dict(os.environ, {"ZV_OWNER_ID": "513"})):
            target.start()
            self.addCleanup(target.stop)
        self.tg = patch.object(api, "tg", return_value={"ok": True, "result": {"message_id": 41}})
        self.send = self.tg.start()
        self.addCleanup(self.tg.stop)

    def private(self, uid, text):
        return api.bot_update({"message": {"from": {"id": uid}, "chat": {"id": uid, "type": "private"}, "text": text}})

    def callback(self, uid, data, target=None):
        return api.bot_update({"callback_query": {"from": {"id": uid}, "data": data,
                               "message": {"message_id": 24, "chat": {"type": "private", "id": target or uid}}}})

    def test_goal_columns_survive_restart_and_video(self):
        day, scorer = "2026-12-13", "Артём 🏒 Орлов"
        api.set_sub("8", True)
        for team, home, mine in (("sal", True, True), ("toros", False, True), ("tolpar", False, False)):
            with self.subTest(team=team), patch.object(api, "sal_priority", return_value=False), \
                    patch.object(api, "bot_name", return_value="dummy_bot"), \
                    patch.object(api, "_goal_file", return_value="clip" if team == "toros" else "") as video, \
                    patch.object(api.time, "sleep") as delay:
                self.send.reset_mock()
                game = dict(o="Соперник", home=home)
                us, them = (2, 1) if home else (1, 2)
                target = (team, day, us, them)
                markup = api.sal_goal_mk(day, us, them) if team == "sal" else api.chat_farm_mk(team, day)

                def goal(assists):
                    if team == "sal":
                        return api.goal_text(game, "🚨 ГОЛ «САЛАВАТА»!", us, them, scorer, 1638, assists)
                    return api.farm_goal_text(team, game, dict(home=home == mine, h=2, a=1, t=1638,
                                                              who=scorer, ast=assists))

                original = goal(["Соколов"])
                for _ in range(2):
                    api.push(original, team=team, silent=not mine, groups=team == "sal", kind="goal",
                             goal=target[1:], **markup)
                    api._cache.clear()  # После смены процесса остаются только JSON и квитанции.
                api._score_details(*target, original)
                video.return_value = "clip"
                api.replay_attached(*target)
                api.replay_attached(*target)
                for _ in range(2):
                    api._score_details(*target, goal(["Соколов", "Ветров"]))
                calls = self.send.call_args_list
                self.assertLessEqual(sum(c.args[0] for c in delay.call_args_list), 0.05)
                methods = ["sendVideo"] if team == "toros" else ["sendMessage", "editMessageMedia"]
                self.assertEqual([call.args[0] for call in calls], methods + ["editMessageCaption"])
                club = "Салават Юлаев" if team == "sal" else api.TEAMS[team]["name"]
                sides = [club, game["o"]] if home else [game["o"], club]
                for i, call in enumerate(calls):
                    payload = json.loads(api._tg_payload(call.kwargs)[0])
                    self.assertEqual(payload["reply_markup"], markup["reply_markup"])
                    if i:
                        self.assertEqual(payload["message_id"], 41)
                    else:
                        self.assertEqual(payload["disable_notification"], not mine)
                    content = payload.get("media", payload)
                    text = content.get("text") or content["caption"]
                    self.assertEqual([line.split() for line in text.splitlines()[1:3]],
                                     [["2", *sides[0].split()], ["1", *sides[1].split()]])
                    self.assertIn("Передачи\nСоколов", text)
                    self.assertEqual("\nВетров" in text, i == len(calls) - 1)
                    raw = text.encode("utf-16-le")
                    spans = content.get("entities") or content["caption_entities"]
                    bold = [raw[e["offset"]*2:(e["offset"]+e["length"])*2].decode("utf-16-le")
                            for e in spans if e["type"] == "bold"]
                    self.assertTrue({scorer, "27:18", "07:18"} <= set(bold), bold)

    def test_final_excludes_provisional_goal(self):
        d, ko = "2026-12-13", 1797148800
        rec = {"home": False, "o": "МХК Молот", "kickoff": ko}
        se = api.board_state("матч завершён", 0, 1)
        on = {"goals": [{"t": 219, "team": "Толпар", "h": 0, "a": 1, "who": "Игрок", "ast": []}]}
        st = {"fin": True, "goals": [], "seq": [[0, 1], [0, 2]]}
        for code, total in [("3st-period", 2), ("finished", 1)]:
            feed, _, us, them = api.farm_events("tolpar", d, rec, dict(se, code=code), on, st, ko+8000, True, ko)
            self.assertEqual((us, them, len(feed)), (total, 0, total))
        self.assertEqual(st["seq"], [[0, 1]])
        self.assertFalse(api.complete_protocol([dict(on["goals"][0], t=0)], se))
        self.assertFalse(api.complete_protocol([dict(on["goals"][0], a=2)], se))
        self.send.assert_not_called()

    def test_saved_result_requires_confirmation(self):
        d, ko = "2026-12-13", 1797148800
        fk = "tolpar|" + d
        rec = {"home": False, "o": "МХК Молот", "kickoff": ko}
        api.load("tfin")[fk] = dict(rec, kickoff=0, ts=ko+8000, d=d, fin=True, us=2, them=0, goals=[{"t": 0, "us": 2, "them": 0}])
        se = api.board_state("матч завершён", 0, 1)
        on = {"board": se, "goals": [{"t": 219, "team": "Толпар", "h": 0, "a": 1, "who": "Игрок", "ast": []}]}
        sources = [{"name": "МХЛ", "score": "1:0", "final": True}]
        info = {"source": "МХЛ", "sources": sources, "sync": "single"}
        with patch.object(api, "team_sources", return_value=(rec, se, on, info)) as read, \
                patch.object(api, "season_team", return_value={d: {"msk": "11:00", "o": rec["o"]}}), \
                patch.object(api, "_t_try", {}), patch.object(api, "_t_next", {"tolpar": (ko, None)}), \
                patch.object(api, "push_team") as send:
            now = ko + 21600
            api.team_pinned("tolpar", now)
            self.assertEqual(api.TL["tolpar"]["us"], 2)
            sources.append({"name": "AllHockey", "score": "1:0", "final": True})
            info["sync"] = "agree"
            api.team_pinned("tolpar", now+10)
            self.assertEqual(read.call_count, 1)
            api.team_pinned("tolpar", now+301)
            saved = api.load("tfin")[fk]
            self.assertEqual((saved["us"], saved["them"], len(saved["goals"])), (1, 0, 1))
            self.assertEqual(saved["kickoff"], ko)
            self.assertEqual(api._t_next["tolpar"][0], 0)
            self.assertTrue(api.TL["tolpar"]["kept"])
            self.assertFalse(api.load("sent"))
            send.assert_not_called()
            self.send.assert_not_called()

    def test_delivery_is_private(self):
        api.set_sub("111222", True)
        api.set_sub("111333", True)
        self.send.side_effect = lambda method, **kw: ({"ok": True, "result": {"message_id": 42}}
                if kw["chat_id"] == 111222 else {"ok": False, "description": "обрыв связи"})
        self.assertEqual(api.push("Гол", team="toros", kind="goal", groups=False), [[111222, 42]])
        self.assertIn("Telegram принял", self.private(111222, "/check")["text"])
        self.assertIn("обрыв связи", self.private(111333, "/check")["text"])
        self.assertNotIn("111333", self.private(111222, "/check")["text"])
        self.assertNotIn("111333", self.private(111222, "/delivery")["text"])
        self.assertIn("111333", self.private(513, "/delivery")["text"])
        self.assertNotIn("111333", json.dumps(api.load("botlog")))
        self.assertIsNone(api.bot_update({"message": {"chat": {"id": -4, "type": "group"}, "text": "/delivery"}}))

    def test_self_check(self):
        self.callback(12, "nt|test|send", target=13)
        self.send.assert_not_called()
        for _ in range(2):
            self.callback(12, "nt|test|send")
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.kwargs["chat_id"], 12)
        self.assertFalse(api.load("subs"))

    def test_events(self):
        api.set_sub("8", True)
        self.assertFalse(api.wants(api.load("subs")["8"], "nat", "pen"))
        for _ in range(2):
            self.callback(8, "nt|nat|pen.1")
        self.callback(8, "nt|toros|goal.0")
        self.callback(8, "nt|sal|start.0")
        self.callback(8, "nt|tolpar|lineup.1")
        sb = api.load("subs")["8"]
        self.assertFalse(api.wants(sb, "nat", "pen"))
        self.assertNotIn("events_nat", sb)
        self.assertFalse(api.wants(sb, "toros", "goal"))
        self.assertTrue(api.wants(sb, "tolpar", "goal"))
        self.assertFalse(api.wants(sb, None, "start"))
        self.assertTrue(api.wants(sb, "tolpar", "lineup"))
        api.set_team_mode("8", "tolpar", "fin")
        self.assertFalse(api.wants(sb, "tolpar", "lineup"))
        self.assertTrue(api.wants(sb, "tolpar", "final"))
        self.assertFalse(api.wants(sb, "tolpar", "recap"))

    def test_team_chat_preferences(self):
        api.set_sub("8", True)
        self.callback(8, "nt|toros|chatinv.0")
        sub = api.load("subs")["8"]
        self.assertFalse(api.wants(sub, "toros", "chatinv"))
        self.assertTrue(api.wants(sub, "toros", "goal"))
        self.assertTrue(api.wants(sub, "tolpar", "chatinv"))
        self.assertTrue(api.wants(sub, "sal", "chatinv"))
        self.assertNotIn("nt|nat", str(api.notify_menu("8")))
        self.assertIn("Чат · приглашения и ответы", str(api.event_menu("8", "sal")))
        api.set_team_mode("8", "tolpar", "fin")
        self.assertFalse(api.wants(sub, "tolpar", "chatinv"))
        self.assertTrue(api.wants(sub, "tolpar", "final"))

    def test_parallel_chat_invites_and_replies(self):
        day = "2026-12-13"
        start = api.ko_at(day, "17:00")
        game = dict(kickoff=start, home=True, o="Соперник")
        calendars = {k: {day: game} for k in api.CHAT_KEYS}
        api.set_sub("8", True)
        message = {"uid": "9", "nm": "Болельщик", "tx": "Вперёд!"}
        with patch.object(api, "chat_cal", side_effect=lambda k: calendars[k]), \
                patch.object(api, "calendar", side_effect=lambda: calendars["sal"]), \
                patch.object(api.time, "sleep"):
            api.chat_invite_tick(start-3000)
            api.chat_invite_tick(start-2950)
            self.send.assert_called_once()
            params = self.send.call_args.kwargs
            self.assertIn("Салавата", params["text"])
            self.assertNotIn("Торос", str(params))
            self.assertNotIn("Толпар", str(params))
            self.assertEqual(params["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], api.APP + "/#chat-" + day)
            self.send.reset_mock()
            for k in api.CHAT_FARM:
                self.assertFalse(api.chat_replied(api.chat_room(k, day), message, "8", start+10))
            self.send.assert_not_called()
            self.assertTrue(api.chat_replied(day, message, "8", start+11))
            self.send.reset_mock()
            calendars["sal"] = {}
            api.load("sent").clear()
            api.chat_invite_tick(start-3000)
            api.chat_invite_tick(start-2900)
            self.assertEqual(self.send.call_count, 2)
            urls = [c.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"] for c in self.send.call_args_list]
            self.assertEqual(set(urls), {api.APP + "/#chat-" + k + "-" + day for k in api.CHAT_FARM})
            for k in api.CHAT_FARM:
                self.assertTrue(api.chat_replied(api.chat_room(k, day), message, "8", start+12))
                self.assertFalse(api.chat_replied(api.chat_room(k, day), message, "8", start+13))
            self.assertEqual(self.send.call_count, 4)

    def test_priority_does_not_stop_feeds_or_replay_goals(self):
        day = "2026-12-13"
        ko = api.ko_at(day, "17:00")
        game = dict(kickoff=ko, home=True, o="Соперник")
        api.set_sub("8", True)
        for k in api.CHAT_FARM:
            api.event_setting("8", k, "period", True)
            api.event_setting("8", k, "recap", True)
        with patch.object(api, "calendar", return_value={day: game}), patch.object(api, "_t_next", {}), \
                patch.object(api, "team_sources") as read, patch.object(api, "farm_lineup"), patch.object(api.time, "sleep"):
            self.assertFalse(api.sal_priority(ko-5))
            self.assertTrue(api.sal_priority(ko+5))  # лига не прислала первый период
            api.LIVE.update(d=day, on=True, kickoff=ko, period=4, fin=False)
            self.assertTrue(api.sal_priority(ko+3*3600+5))
            for k in api.CHAT_FARM:
                team = api.CLUBS[k]
                board = dict(api.board_state("1-й период", 1, 0), score_only=False)
                feed = dict(goals=[dict(t=20, team=team, h=1, a=0, who="Игрок", ast=["Ассистент"])],
                            pens=[dict(t=30, team=team, who="Игрок", why="Подножка", min=2, served="")],
                            comp={"A": ["Игрок"], "B": []})
                read.return_value = (game, board, feed, {})
                api.team_tick(k, ko+60)
                board.update(period=2)
                api.team_tick(k, ko+300)
                lv = api.chat_lv(k, day)
                self.assertEqual((lv["us"], lv["goals"][0]["a"], len(lv["pens"])), (1, ["Ассистент"], 1))
                if k == "tolpar":
                    board.update(code="finished", period=3)
                    api.team_tick(k, ko+400)
                    self.assertTrue(api.TL[k]["fin"])
                else:
                    toros = (game, board, feed, {})
            self.send.assert_not_called()
            api.LIVE["fin"] = True
            self.assertFalse(api.sal_priority(ko+410))
            api.team_tick("tolpar", ko+410)
            read.return_value = toros
            api.team_tick("toros", ko+410)
            self.send.assert_not_called()
            toros[1].update(h=2)
            toros[2]["goals"].append(dict(t=1400, team="Торос", h=2, a=0, who="Второй", ast=[]))
            api.team_tick("toros", ko+440)
            api.team_tick("toros", ko+460)
            self.send.assert_called_once()
            self.assertIn("Второй", self.send.call_args.kwargs["text"])

    def test_backup_and_alarm(self):
        import zipfile
        api.set_sub("7", True)
        api.load("game")["7"] = {"picks": {"2026-12-13": [1, 2]}}
        api.save("game")
        t = 1797171600
        api.TL["toros"] = dict(on=True, kickoff=t-1200, ts=t-600, period=1)
        api.monitor_tick(t)
        api.monitor_tick(t+60)
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.kwargs["chat_id"], 513)
        with zipfile.ZipFile(os.path.join(api.DATA, "snapshots", "2026-12-13.zip")) as z:
            self.assertEqual(json.loads(z.read("game.json")), api.load("game"))
            self.assertEqual(json.loads(z.read("subs.json")), api.load("subs"))
        self.assertIn("Торос", api.server_panel())

    def test_sources(self):
        day = "2026-12-13"
        page = '<noscript><a href="/stat/vhl/2027/336/match/100470-SKA_VMF_Toros/online">13.12.2026 17:00 VHL СКА-ВМФ - Торос (1:0) live! 2-й период</a></noscript>'
        b = api.allhockey_board(page, "toros", day, "СКА-ВМФ")
        self.assertEqual((b["home"], b["h"], b["period"]), (False, 1, 2))
        self.assertIsNone(api.allhockey_board(page, "toros", "2026-12-12", "СКА-ВМФ"))
        self.assertIsNone(api.allhockey_board(page, "toros", day, "Звезда"))
        page = '<section class="m-t m-t-date"><li class="m-date">13 декабря, воскресенье</li><li class="m-ok"><a><u>Ок</u><b>Россия</b><i>5:1</i><b>Казахстан</b></a></li></section>'
        live = api.livesport_board(page, "nat", day, "Казахстан")
        self.assertEqual((live["code"], live["h"], live["a"]), ("finished", 5, 1))
        self.assertIsNone(api.livesport_board(page, "nat", "2026-12-14", "Казахстан"))

    def test_consensus(self):
        st = {}
        first = api.board_state("1-й период", 0, 0)
        second = api.board_state("2-й период", 1, 0)
        rows = [("ВХЛ", first), ("Спорт-Экспресс", second), ("AllHockey", second)]
        winner, meta = api.choose_board(rows, {}, False, st, 200)
        self.assertEqual((winner["period"], meta["sync"]), (2, "conflict"))
        prev = dict(us=0, them=1, period=2)
        self.assertIsNone(api.choose_board(rows[:1], prev, False, st, 210)[0])
        dropped = [("ВХЛ", dict(second, h=0))]
        self.assertIsNone(api.choose_board(dropped, prev, False, st, 220)[0])
        for sec in (270, 320, 370, 420):
            self.assertIsNone(api.choose_board(dropped, prev, False, st, sec)[0])
        self.assertNotIn("review", st)

    def test_last_second_review_requires_continuous_league_protocol(self):
        prev = dict(period=2, us=1, them=0)
        board = dict(api.board_state("2-й период", 0, 0), score_only=False, proof={})
        for name in ("КХЛ", "ВХЛ", "МХЛ"):
            for home in (False, True):
                key = "1:0" if home else "0:1"
                st = dict(goals=[key], goal_times={key: 2399})
                rows = [(name, board), ("Спорт-Экспресс", board)]
                for sec in (0, 35, 70, 140, 170, 205, 235, 260):
                    result, meta = api.choose_board(rows, prev, home, st, sec)
                    self.assertIsNone(result)
                    self.assertFalse(meta.get("correction"))
                self.assertTrue(api.choose_board(rows, prev, home, st, 290)[1]["correction"])
                self.assertNotIn("review", st)
                for sec in (310, 350, 390, 430, 470):
                    self.assertIsNone(api.choose_board([(name, dict(board, old=True)), rows[1]], prev, home, st, sec)[0])
                self.assertNotIn("review", st)

    def test_overtime_after_siren(self):
        html = ('<div class="game__status">Матч завершен</div><div class="game__score">2:1</div>'
                '<strong>Статистика матча: </strong> Голы: 2-1 ; Броски в створ: 24-25<p>'
                '<strong>Статистика овертайма: </strong> Голы: 1-0 ; Броски в створ: 1-0<p>'
                '<strong>Окончание овертайма</strong>')
        official = api.league_header(html, "toros")
        behind = api.board_state("овертайм", 1, 1)
        chosen, info = api.choose_board([("ВХЛ", official), ("Спорт-Экспресс", behind), ("AllHockey", behind)],
                                        {}, False, {}, 200)
        self.assertEqual((chosen["code"], chosen["x"], chosen["period"], chosen["h"]), ("finished", "ОТ", 4, 2))
        self.assertEqual((info["source"], info["sync"]), ("ВХЛ", "conflict"))
        per = api.period_stats(api.league_stats(html), False)
        self.assertEqual((per["now"]["goals"], per["ps"][-1]["sc"]), ([1, 2], [0, 1]))
        self.assertEqual(api.league_header(html + "Окончание серии буллитов", "toros")["x"], "Б")

    def test_farm_final_statistics(self):
        # МХЛ, 23 декабря. Вторая пауза и итог озаглавлены одинаково.
        d, now = "2026-12-23", 1798040479
        rec = dict(home=True, o="Белые медведи")
        text = "<strong>Статистика матча: </strong> Голы: 4-1 ; Броски в створ: 23-24 ; Вбрасывания: 18-18 ; Штраф: 0-4<p>"
        per = api.period_stats(api.league_stats(text), True)
        game = dict(date=d, league="МХЛ", home="Толпар", away="Белые Медведи", live=False, score=[4, 2],
                    extra="", stats=dict(goals=[4, 2], sog=[30, 32], fo=[27, 28], pim=[0, 6]))
        card = dict(updated=now-26, game=game)

        def recap(snapshot, score=(4, 2)):
            with patch.object(api, "season_team", return_value={d: dict(home=True, o="Белые Медведи")}), \
                    patch.object(api.day_details.cards, "public", return_value=snapshot), \
                    patch.object(api, "optional_notice") as notice:
                api.more_notices("tolpar", rec, dict(period=3, code="finished", x=""), {"fin": False},
                                 [dict(us=1, them=0, who="Автор", a=[])], [], *score, now, False, per, d)
                self.assertEqual(notice.call_count, 1)
                return notice.call_args.args[2].splitlines()[1:]

        goals = ["1:0 · Автор"]
        self.assertEqual(recap(card), goals + ["Броски в створ · 30:32", "Вбрасывания · 27:28", "Штраф · 0:6"])
        for bad in (None, dict(card, stale=True), dict(card, pending=True), dict(card, updated=now-500),
                    dict(card, game=dict(game, live=True)), dict(card, game=dict(game, partial=True)),
                    dict(card, game=dict(game, date="2026-12-22")),
                    dict(card, game=dict(game, away="Молот")), dict(card, game=dict(game, league="ВХЛ")),
                    dict(card, game=dict(game, stats={"sog": [0, None]}))):
            self.assertEqual(recap(bad), goals)
        # Даже если в третьем нет голов, нельзя брать строку второго перерыва.
        self.assertEqual(recap(card, (4, 1)), goals)
        self.assertEqual(recap(None, (4, 1)), goals)
        repeated = dict(game, score=[4, 1], stats=per["now"], periodStats=[{}, {}, {"goals": [0, 0]}])
        self.assertEqual(recap(dict(card, game=repeated), (4, 1)), goals)
        self.assertEqual(recap(dict(card, game=dict(repeated, stats=dict(per["now"], sog=[30, 32]))),
                               (4, 1))[1], "Броски в створ · 30:32")

    def test_farm_period_sums(self):
        rec = dict(home=False, o="Нефтяник")
        parts = {str(i+1): dict(goals=g, sog=s) for i, (g, s) in enumerate((
            ([0, 1], [7, 9]), ([1, 0], [9, 7]), ([0, 0], [6, 8]), ([0, 1], [2, 3])))}
        parts["now"] = dict(goals=[1, 1], sog=[16, 16])
        for extra, goals in (("ОТ", [0, 1]), ("Б", [0, 0])):
            parts["4"]["goals"] = goals
            with patch.object(api.day_details.cards, "public", return_value=None):
                stats = api.farm_final_stats("toros", "2026-12-22", rec, 2, 1, extra, api.period_stats(parts, False), 0)
                self.assertEqual(stats, {"sog": [27, 24]})

    def test_statistics_and_strength(self):
        import gzip
        for key, file, shots in [("toros", "vhl-online-904444", [37, 22]), ("tolpar", "mhl-text-903455", [49, 26])]:
            with gzip.open(os.path.join(os.path.dirname(__file__), "fixtures", file + ".html.gz"), "rt") as f:
                html = f.read()
            self.assertEqual(api.league_header(html, key)["code"], "finished")
            per = api.period_stats(api.league_stats(html), False)
            self.assertEqual(per["now"]["sog"], shots[::-1])
            self.assertEqual([x["p"] for x in per["ps"]], [1, 2, 3])
        data = dict(period=2, clock=1320, pens=[dict(mine=False, t=1290, min=2)])
        self.assertEqual(api.strength_at(data), {"ours": True, "left": 90, "t": 1320})
        self.assertIsNone(api.strength_at(dict(data, goals=[dict(t=1310, mine=True)])))
        self.assertIsNone(api.strength_at(dict(data, clock=1450)))

    def test_no_invented_goals_when_sources_fail(self):
        key, day = "toros", "2026-12-13"
        ko = api.ko_at(day, "17:00")
        game = {"o": "СКА-ВМФ", "home": False, "msk": "17:00"}
        with patch.object(api, "team_match", side_effect=OSError), patch.object(api, "online_feed", return_value=None), \
                patch.object(api, "season_team", return_value={day: game}), patch.object(api, "farm_tg_lineup"), \
                patch.object(api, "extra_sources", return_value={"AllHockey": lambda: api.board_state("2-й период", 1, 2)}) as source:
            api.team_tick(key, ko+3800)
            l = api.TL[key]
            self.assertEqual((l["us"], l["them"], l["goals"], l["source"]), (2, 1, [], "AllHockey"))
            source.return_value = {}
            api.team_tick(key, ko+3900)
            self.assertTrue(l["wait"])
            self.assertEqual((l["us"], l["them"], l["ts"]), (2, 1, ko+3800))
            self.send.assert_not_called()

    def test_salavat_board_and_recovery(self):
        day = "2026-12-13"
        ko = api.ko_at(day, "17:00")
        game = dict(o="Ак Барс", home=True, kickoff=ko)
        board = api.board_state("1-й период", 1, 0)
        with patch.object(api.khl_live, "read", return_value=None), \
                patch.object(api, "calendar", return_value={day: game}), patch.object(api, "se_match_id", return_value=None), \
                patch.object(api, "extra_sources", return_value={"AllHockey": lambda: board}), \
                patch.object(api, "push", return_value=[]) as push, patch.object(api, "chat_mk", return_value={}):
            api.live_tick(ko+100)
            api.live_tick(ko+120)
            self.assertEqual((api.LIVE["us"], api.LIVE["them"], api.LIVE["period"]), (1, 0, 1))
            self.assertEqual([x.kwargs.get("kind") for x in push.call_args_list], ["start", "goal"])
            with patch.object(api, "sr_match_id", return_value="42"), patch.object(api, "fetch", return_value=""), \
                    patch.object(api, "parse_goals", return_value=[(99, "Иван Иванов", [])]), \
                    patch.object(api, "our_surnames", return_value={"Иванов"}):
                api.sr_goals_tick(day, game, ko+135)
                self.assertEqual(push.call_count, 2)
                self.assertEqual(api.LIVE["goals"][0]["who"], "Иван Иванов")

    def test_slow_source_does_not_block_others(self):
        import threading
        ready, release = threading.Event(), threading.Event()

        def slow():
            ready.set()
            release.wait(5)
            return "finished"

        def fast():
            ready.wait(1)
            return "live"

        key = ("test", "2026-12-13")
        try:
            result = api.read_sources(*key, {"a": slow, "b": fast}, timeout=0.1)
            self.assertEqual(result, {"b": "live"})
        finally:
            release.set()
        self.assertEqual(api.read_sources(*key, {"a": lambda: "duplicate"}), {"a": "finished"})

    def test_no_legacy_nat_assist_edit(self):
        api.set_sub("71", True)
        st = {"goals": [], "fin": False}
        rec = {"home": True, "o": "Казахстан"}
        goal = dict(t=704, p=1, who="Егор Сурин", ast=[], home=True, h=1, a=0)
        se = dict(h=1, a=0, goals=[goal], pens=[])
        with patch.object(api, "push_team", return_value=[[71, 22]]) as send:
            api.nat_events("nat", rec, se, st, 100, False)
            goal["ast"] = ["Никита Гусев"]
            api.nat_events("nat", rec, se, st, 130, False)
            api.nat_events("nat", rec, se, st, 140, False)
            send.assert_called_once()
            self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
