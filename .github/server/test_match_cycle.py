"""Сквозные проверки уведомлений при перезапуске, отказе и смене суток. Строго без сети."""
from contextlib import ExitStack
from datetime import datetime, timedelta
from unittest.mock import patch
import io
import os
import tempfile
import unittest
import urllib.error

with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, ZV_DATA=temp, BOT_TOKEN="offline"):
    import api

original_tg = api.tg


DAY = "2026-12-16"
KICK = api.ko_at(DAY, "19:30")
GAME = dict(o="Ак Барс", home=False, kickoff=KICK, deadline=KICK - 600)


class MatchCycle(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        self.calls = []
        self.interrupted = False
        self.now = KICK
        stack.enter_context(patch.dict(os.environ, ZV_OWNER_ID="111"))
        stack.enter_context(patch.multiple(api, DATA=folder, TOKEN="offline", APP="https://example.test", BOTLOG=[],
                                          _cache={}, TL={}, LIVE={}, BOT_NAME={"v": "offline_bot"}))
        stack.enter_context(patch.object(api, "calendar", return_value={DAY: GAME}))
        stack.enter_context(patch.object(api, "_goal_file", return_value=""))
        stack.enter_context(patch.object(api, "tg", side_effect=self.send))
        stack.enter_context(patch.object(api.time, "time", side_effect=lambda: self.now))
        stack.enter_context(patch.object(api.time, "sleep"))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Выход в сеть")))
        self.users = api.load("subs")
        self.users.update({"111": dict(on=True), "222": dict(on=True), "333": dict(on=False)})
        api.save("subs")
        api.load("groups").update({"-1111": dict(on=True), "-2222": dict(on=False)})
        api.save("groups")

    def send(self, method, **kw):
        self.calls.append((method, kw["chat_id"]))
        if self.interrupted and kw["chat_id"] == 111:
            raise SystemExit("Имитируем остановку процесса")
        return {"ok": True, "result": {"message_id": len(self.calls)}}

    def test_monitor_and_calendar(self):
        self.assertFalse(api.live_warnings(KICK - 1801))
        self.assertIn("заявки", api.live_warnings(KICK - 1800)[0])
        api.load("lineups")[DAY] = dict(ok=True)
        self.assertFalse(api.live_warnings(KICK - 1799))
        t = KICK + 2 * 3600 + 35 * 60
        self.assertEqual(datetime.fromtimestamp(t, api.UFA).day, 17)
        self.assertEqual(api.sal_live_game(t), (DAY, GAME))
        self.assertIn("без трансляции", api.live_warnings(t)[0])
        api.LIVE.update(d=DAY, kickoff=KICK, on=True, period=4, ts=t, activity=t)
        self.assertFalse(api.live_warnings(t))
        self.assertIn("нет свежего", api.live_warnings(t + 301)[0])
        api.LIVE.update(ts=t + 301, sync="conflict", conflict_since=t)
        self.assertIn("расходятся", api.live_warnings(t + 301)[0])
        api.LIVE.update(sync="ok", intermission=True, ts=t + 1600)
        self.assertFalse(api.live_warnings(t + 1600))
        api.LIVE["fin"] = True
        api.load("finals")[DAY] = dict(us=2, them=1)
        self.assertFalse(api.live_warnings(t + 2400))
        self.assertIsNone(api.sal_live_game(KICK + 4 * 3600 + 1)[0])

    def test_opt_back_into_reminders_only(self):
        def cmd(text):
            return api.bot_update({"message": {"chat": {"type": "private", "id": 111}, "text": text}})
        cmd("/stop")
        cmd("/remind")
        self.assertTrue(api.remind_enabled(self.users["111"]))
        for kind in ("goal", "chatinv", "news", "lineup", "recap"):
            self.assertFalse(api.wants(self.users["111"], "sal", kind))
        cmd("/stop")
        self.assertFalse(api.remind_enabled(self.users["111"]))

    def test_no_lost_lineup_on_toggle(self):
        for k in api.CLUBS:
            api.event_setting("111", k, "lineup", True)
            api.event_setting("111", k, "goal", False)
            for on in [False, False, True, True]:
                if k == "sal":
                    api.set_goals("111", on)
                else:
                    api.set_team("111", k, on)
                self.assertEqual(api.wants(self.users["111"], k, "lineup"), on and k != "nat")
                self.assertFalse(api.wants(self.users["111"], k, "goal"))

    def test_interrupted_broadcast(self):
        self.interrupted = True
        with self.assertRaises(SystemExit):
            api.push("Гол", kind="goal", goal=(DAY, 1, 0))
        self.interrupted = False
        api._cache.clear()
        api.push("Гол", kind="goal", goal=(DAY, 1, 0))
        self.assertCountEqual([cid for _, cid in self.calls], [111, 222, -1111])
        self.assertIn("111", next(r for r in api.load("delivery")["rows"] if r["kind"] == "goal")["failed"])
        api._cache.clear()
        api.push("Гол", kind="goal", goal=(DAY, 1, 0))
        self.assertEqual(len(self.calls), 3)

    def test_crash_before_live_save(self):
        for team in api.CLUBS:
            with self.subTest(team=team):
                self.calls.clear()
                for _ in range(2):
                    api.push("Старт", kind="start", team=team, delivery_key=team + "|" + DAY + "|start")
                    api.push("Гол", kind="goal", team=team, goal=(DAY, 0, 1))
                    api._cache.clear()
                if team == "nat":
                    self.assertEqual(self.calls, [])
                    self.assertNotIn(api._notice_key(team, DAY, 0, 1), api.load("goal_notices"))
                    continue
                self.assertCountEqual([cid for _, cid in self.calls], [111, 222, -1111] * 2)
                with patch.object(api.goal_media, "cancel"):
                    api._cancel_goal(team, DAY, 0, 1)
                api.push("Новый гол", team=team, kind="goal", goal=(DAY, 0, 1))
                self.assertEqual(len(self.calls), 9)

    def test_results_crash(self):
        day = (datetime.now(api.UFA).date() - timedelta(days=1)).isoformat()
        points = dict(gf=2, ga=1, mgr=150, coach=20, agent=1, tot=171)
        match = dict(gf=2, ga=1, o="Ак Барс", s=dict.fromkeys("pqr", points))
        with patch.object(api, "uid_by_pid", return_value=dict(p="111", q="222", r="333")), \
                patch.object(api, "results", return_value={day: match}):
            self.interrupted = True
            with self.assertRaises(SystemExit):
                api.announce()
            self.interrupted = False
            api._cache.clear()
            self.assertNotIn(day + "res", api.load("sent"))
            api.announce()
            api._cache.clear()
            api.announce()
            self.assertCountEqual([cid for _, cid in self.calls], [111, 222, -1111])
            self.assertIn(day + "res", api.load("sent"))

    def test_away_score_order(self):
        snaps = {"1": dict(sog=[10, 6]), "2": dict(sog=[18, 13]), "3": dict(sog=[29, 20])}
        rows = [("1:0", 61, "Фамилия", True, 1, 0)]
        part = api.period_text(GAME, 1, snaps, (1, 0))
        self.assertIn("Ак Барс 0:1 Салават Юлаев", part)
        self.assertIn("6 : 10", part)
        text = api.periods_table(GAME, snaps, rows, (1, 0))
        self.assertIn("3-й 0:1", text)
        self.assertIn("всего 20:29", text)
        self.assertEqual(snaps["3"]["sog"], [29, 20])

    def test_final_crash_and_vote(self):
        for uid in self.users:
            api.load("game")[uid] = {"picks": {DAY: dict(w="S", gf=2, ga=1)}}
        api.save("game")
        def run():
            api.final_whistle(DAY, GAME, 2, 1, "ОТ", ["Иванов"])
        self.interrupted = True
        with self.assertRaises(SystemExit):
            run()
        self.interrupted = False
        api._cache.clear()
        run()
        api.load("mvp")[DAY]["v"]["111"] = 0
        api.save("mvp")
        api._cache.clear()
        run()
        self.assertEqual(api.load("mvp")[DAY]["v"]["111"], 0)
        self.assertCountEqual([cid for _, cid in self.calls], [111, 222] * 3 + [-1111] * 2)

    def test_pause_in_flight(self):
        def stop(method, **kw):
            api.load("control")["features"] = {"vote": False}
            return self.send(method, **kw)
        with patch.object(api, "tg", side_effect=stop):
            self.assertFalse(api.reminder_tick(KICK - 2400))
        self.assertNotIn(DAY + "last", api.load("sent"))
        api.load("control")["features"]["vote"] = True
        self.assertTrue(api.reminder_tick(KICK - 2340))
        self.assertEqual(self.calls, [("sendMessage", 111), ("sendMessage", 222)])

    def test_pre_body_connection_reset(self):
        with patch.object(api, "tg", original_tg), patch.object(api, "send_slot"), \
                patch.object(api.urllib.request, "urlopen", side_effect=[
                    urllib.error.URLError(ConnectionResetError()), ConnectionResetError(),
                    io.BytesIO(b'{"ok":true,"result":{"message_id":7}}')]) as req:
            self.assertTrue(api.tg("sendMessage", chat_id=111, text="Тест")["ok"])
            self.assertEqual(req.call_count, 3)


if __name__ == "__main__":
    unittest.main()
