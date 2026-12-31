"""Перед матчем «Салавата». Временные JSON, календарь и Telegram без сетевых вызовов."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as _tmp, patch.dict(os.environ, ZV_DATA=_tmp, BOT_TOKEN="test", ZV_OWNER_ID="101"):
    import api


DAY, PREV = "2026-12-16", "2026-12-15"
APP = "https://test.invalid"
PICK = dict(w="S", gf=3, ga=2)


def at(clock):
    return datetime.fromisoformat(DAY + "T" + clock + "+05:00").timestamp()


class Pregame(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        page = path / "index.html"
        page.write_text('const CAL=[["2026-12-16","19:30","Ак Барс",0]];\n', encoding="utf8")
        self.now = at("17:20")
        for p in (patch.dict(os.environ, ZV_OWNER_ID="101"),
                  patch.object(api, "TOKEN", "test"), patch.object(api, "APP", APP),
                  patch.object(api, "DATA", tmp.name), patch.object(api, "PAGE", str(page)),
                  patch.object(api, "RAZBOR", str(path / "razbor.json")), patch.object(api, "NEWS", str(path / "news.json")),
                  patch.object(api, "ALERTS", str(path / "alerts.json")), patch.object(api, "RESULTS", str(path / "results.json")),
                  patch.object(api, "_cache", {}), patch.object(api, "_cal", {"mtime": 0, "games": {}}),
                  patch.object(api, "BOTLOG", []), patch.object(api, "LIVE", {}),
                  patch.object(api, "bot_name", return_value="pregame_test_bot"),
                  patch.object(api.time, "time", side_effect=lambda: self.now), patch.object(api.time, "sleep"),
                  patch.object(api, "tg", side_effect=self.telegram),
                  patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть отключена"))):
            p.start()
            self.addCleanup(p.stop)
        self.store("subs", {"101": {"on": True}, "102": {"on": True, "goals": False},
                            "103": {"on": False}, "104": {"on": True, "remind": False},
                            "105": {"on": True, "events_sal": ["goal"]}})
        self.store("groups", {"-200": {"on": True}, "-201": {"on": False}})
        self.store("game", {"101": {"picks": {DAY: PICK}}, "105": {"picks": {DAY: PICK}}})

    @staticmethod
    def store(name, obj):
        api._cache[name] = obj
        api.save(name)

    @staticmethod
    def telegram(method, **kw):
        return {"ok": True, "result": {"message_id": 500 + abs(kw["chat_id"])}}

    @staticmethod
    def restart():
        api._cache.clear()
        api.BOTLOG.clear()
        api.tg.reset_mock()

    def messages(self):
        calls = [c.kwargs for c in api.tg.call_args_list if c.args[0] == "sendMessage"]
        self.assertEqual(len(calls), len({p["chat_id"] for p in calls}), "Дубль одному получателю")
        return {p["chat_id"]: p for p in calls}

    def tick(self, clock):
        self.now = at(clock)
        return api.reminder_tick(self.now)

    @staticmethod
    def command(cmd):
        return api.bot_update({"message": {"text": cmd, "chat": {"type": "private", "id": 101}, "from": {"id": 101}}})

    @staticmethod
    def request(method, path, data=None, uid="102"):
        h = object.__new__(api.H)
        h.path = path
        h.user = lambda: {"id": uid, "name": "Пользователь"}
        h.send = lambda status, obj: (status, obj)
        h.body = lambda: data
        return getattr(h, "do_" + method)()

    def put(self, picks):
        return self.request("PUT", "/api/d/game/102", {"picks": picks})

    def test_time_and_two_reminders_after_restart(self):
        game = api.calendar()[DAY]
        self.assertEqual((game["kickoff"], game["deadline"]), (at("21:30"), at("21:20")))
        self.assertFalse(self.tick("17:19:59"))
        self.assertTrue(self.tick("17:20"))
        calls = self.messages()
        self.assertEqual(set(calls), {101, 102, -200})
        self.assertIn("Ак Барс — Салават Юлаев", calls[102]["text"])
        day = json.loads(api._tg_payload(calls[102])[0])["text"]
        self.assertIn("Сегодня играем в гостях\nАк Барс\nСалават Юлаев", day)
        self.assertIn("21:20 Конец приёма прогнозов\n21:30 Начало матча", day)
        self.assertNotIn("уже принят", day)
        self.assertNotIn("угадай", json.loads(api._tg_payload(calls[101])[0])["text"])
        self.assertIn("уже принят", json.loads(api._tg_payload(calls[101])[0])["text"])
        for value in ("21:30", "21:20", "Уфе"):
            self.assertIn(value, calls[102]["text"])
        self.assertIn("уже принят", calls[101]["text"])
        self.assertNotIn("уже принят", calls[102]["text"])
        for uid in (101, 102):
            button = calls[uid]["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(button["web_app"]["url"], APP + "/#game")
        group = calls[-200]["reply_markup"]["inline_keyboard"][0][0]
        self.assertIn("?startapp=game", group["url"])
        self.assertNotIn("web_app", group)
        self.restart()
        self.assertFalse(self.tick("18:00"))
        self.assertFalse(self.tick("20:34:59"))
        self.assertTrue(self.tick("20:35"))
        self.assertEqual(set(self.messages()), {101, 102})
        self.assertIn("21:20", self.messages()[102]["text"])
        self.restart()
        self.assertFalse(self.tick("21:00"))
        self.assertFalse(self.tick("21:20"))
        self.assertFalse(self.tick("21:30"))
        self.assertFalse(self.messages())
        self.assertTrue(all(api.load("sent").get(DAY + k) for k in ("day", "last")))
        rows = [r for r in api.load("delivery")["rows"] if r["kind"] == "remind"]
        self.assertEqual([set(r["ok"]) for r in rows if r["team"] == "sal"], [{"101", "102"}] * 2)
        self.assertEqual([r["ok"] for r in rows if r["team"] == "groups"], [["-200"]])

    def test_late_start_does_not_replay_day_or_remind_after_pick(self):
        self.assertFalse(self.tick("20:30"))
        self.assertEqual(self.put({DAY: PICK})[0], 200)
        self.restart()
        self.assertTrue(self.tick("20:36"))
        self.assertEqual(set(self.messages()), {101})
        self.assertFalse(api.load("sent").get(DAY + "day"))

    def test_no_match_no_token_and_voting_paused(self):
        self.assertFalse(api.reminder_tick(at("17:30") - 86400))
        with patch.object(api, "TOKEN", ""):
            self.assertFalse(self.tick("17:30"))
        self.store("control", {"features": {"vote": False}})
        self.assertFalse(self.tick("17:30"))
        self.assertEqual(self.put({DAY: PICK})[0], 403)
        self.assertFalse(self.messages())
        self.assertFalse(api.load("sent"))
        self.store("control", {})
        self.assertTrue(self.tick("17:31"))

    def test_unknown_kickoff_never_announces_a_placeholder_time(self):
        Path(api.PAGE).write_text('const CAL=[["2026-12-16","","Ак Барс",0]];\n', encoding="utf8")
        self.assertTrue(api.calendar()[DAY]["unknown_time"])
        self.assertFalse(self.tick("22:00"))
        api.tg.assert_not_called()

    def test_current_pick_and_optout_are_rechecked_before_delivery(self):
        self.store("subs", {str(i): {"on": True} for i in range(120, 123)})

        def during_send(method, **params):
            if params["chat_id"] == 120:
                api.set_remind("121", False)
                self.store("game", {"122": {"picks": {DAY: PICK}}})
            return self.telegram(method, **params)

        api.tg.side_effect = during_send
        self.assertTrue(self.tick("20:36"))
        self.assertEqual(set(self.messages()), {120})
        self.assertEqual(api.load("delivery")["rows"][-1]["ok"], ["120"])

    def test_remind_and_stop_are_independent(self):
        self.command("/remind")
        self.restart()
        sb = api.load("subs")["101"]
        self.assertTrue(api.wants(sb, "sal", "goal"))
        self.assertFalse(sb["remind"])
        self.assertNotIn(("101", True), api.remind_targets(api.load("subs"), api.load("game"), DAY, "101"))
        self.command("/remind")
        self.assertIn(("101", True), api.remind_targets(api.load("subs"), api.load("game"), DAY, "101"))
        self.command("/stop")
        self.restart()
        self.assertFalse(api.wants(api.load("subs")["101"], "sal", "goal"))
        self.assertNotIn(("101", True), api.remind_targets(api.load("subs"), api.load("game"), DAY, "101"))

    def test_miniapp_reminders_do_not_overwrite_event_choices(self):
        for enabled in (False, True):
            result = self.request("POST", "/api/subscribe", {"on": enabled}, "105")
            self.assertEqual(result[0], 200)
            self.assertEqual(result[1]["sub"], enabled)
            self.restart()
            self.assertEqual(self.request("GET", "/api/me", uid="105")[1]["sub"], enabled)
            sb = api.load("subs")["105"]
            self.assertTrue(api.wants(sb, "sal", "goal"))
            self.assertFalse(api.wants(sb, "sal", "pen"))

    def test_interrupted_reminder_resumes_without_resending(self):
        self.store("subs", {str(i): {"on": True} for i in range(120, 140)})

        def interrupted(method, **params):
            if params["chat_id"] == 120:
                raise SystemExit()
            return self.telegram(method, **params)

        api.tg.side_effect = interrupted
        with self.assertRaises(SystemExit):
            self.tick("20:36")
        started = set(self.messages())
        self.assertIn(120, started)
        self.restart()
        api.tg.side_effect = self.telegram
        self.assertTrue(self.tick("20:37"))
        resumed = set(self.messages())
        self.assertTrue(resumed)
        self.assertFalse(started & resumed)
        self.assertEqual(started | resumed, set(range(120, 140)))
        self.restart()
        self.assertFalse(self.tick("20:38"))
        self.assertFalse(self.messages())

    def test_failed_receipts_and_timeout_are_not_retried(self):
        api.tg.side_effect = lambda method, **p: ({"ok": False, "error_code": 403} if p["chat_id"] == 102
                                                 else {"ok": False, "description": "Нет подтверждения Telegram"})
        self.assertTrue(self.tick("20:36"))
        self.assertEqual(set(self.messages()), {101, 102})
        self.restart()
        self.assertFalse(self.tick("20:37"))
        api.tg.assert_not_called()
        self.assertFalse(api.load("subs")["102"]["on"])
        self.assertEqual(set(api.load("delivery")["rows"][-1]["failed"]), {"101", "102"})
        self.assertIn("Без подтверждения", api.check_message("101")[0])

    def test_vote_window_ownership_and_immutable_pick(self):
        self.now = at("00:00") - 1
        self.assertEqual(self.put({DAY: PICK})[0], 409)
        self.now += 1
        self.assertEqual(self.request("PUT", "/api/d/game/105", {"picks": {DAY: PICK}})[0], 403)
        self.assertEqual(self.put({DAY: dict(w="O", gf="1", ga="2")}), (200, {"ok": True, "added": 1}))
        self.restart()
        self.assertEqual(self.put({DAY: PICK})[1]["added"], 0)
        self.assertEqual(api.load("game")["102"]["picks"][DAY]["gf"], 1)
        self.now = at("21:20")
        self.assertEqual(self.request("PUT", "/api/d/game/106", {"picks": {DAY: PICK}}, "106")[0], 409)

    def test_invalid_predictions_do_not_create_an_accepted_pick(self):
        for change in ({"gf": 2}, {"w": "O"}, {"gf": 4, "ot": "y"}, {"ga": 0, "fg": "O"},
                       {"gf": 0, "w": "O", "fg": "S"}, {"gf": 3.8}, {"ga": False}):
            with self.subTest(change=change):
                self.assertEqual(self.put({DAY: dict(PICK, **change)})[0], 400)
        self.assertEqual(self.put({DAY: PICK, "2026-12-18": PICK})[0], 400)
        self.assertNotIn("102", api.load("game"))
        self.assertNotIn("102", api.load("pids"))
        self.assertIn(("102", False), api.remind_targets(api.load("subs"), api.load("game"), DAY, "101"))
        self.assertEqual(self.put({DAY: PICK})[1]["added"], 1)

    def test_failed_save_restores_memory_and_disk(self):
        self.store("game", {"102": {"picks": {PREV: PICK}}})
        api.pid_of("102")
        with patch.object(api, "save", side_effect=OSError("диск")), self.assertRaises(OSError):
            self.put({PREV: {}, DAY: PICK})
        self.assertEqual(api.load("game")["102"]["picks"], {PREV: PICK})
        self.restart()
        self.assertEqual(api.load("game")["102"]["picks"], {PREV: PICK})

    def test_score_export_after_deadline_for_current_and_legacy_predictions(self):
        pick = dict(PICK, fg="S", ot="y", sh="hi", sim={"gf": 2, "ga": 1, "p": .56, "ev": [[1, 1, "PRIVATE"]]})
        self.now = at("21:20") - 1
        self.assertEqual(self.put({DAY: pick})[0], 200)
        self.assertEqual(self.request("GET", "/api/public/seal")[1], {})
        docs = self.request("GET", "/api/c/game")[1]["docs"]
        self.assertEqual([r["id"] for r in docs if DAY in r["data"]["picks"]], ["102"])
        self.assertEqual(self.request("GET", "/api/c/gameseal")[1]["docs"], [])
        self.restart()
        self.now += 1
        seal = self.request("GET", "/api/public/seal")[1][DAY]
        self.assertEqual(len(seal), 3)
        self.assertNotIn("102", seal)
        current = seal[api.pid_of("102")]
        for field in ("w", "gf", "ga", "fg", "ot", "sh"):
            self.assertEqual(current[field], pick[field])
        self.assertEqual(current["sim"], {"gf": 2, "ga": 1, "p": .56})
        self.assertNotIn("PRIVATE", json.dumps(seal))
        self.assertNotIn("ts", current)
        self.assertNotIn("sim", seal[api.pid_of("101")])
        self.assertEqual(self.request("GET", "/api/c/gameseal")[1]["docs"][0]["data"]["n"], 3)

    def test_morning_recap_and_alarm_after_restart(self):
        Path(api.RAZBOR).write_text(json.dumps(dict(d=PREV, text="Разбор", full=True)), encoding="utf8")
        Path(api.ALERTS).write_text(json.dumps(dict(d=PREV, items=[dict(k="test", text="Серия")])), encoding="utf8")
        for fn in (api.razbor_tick, api.alerts_tick):
            self.assertFalse(fn(at("08:59")))
        self.assertFalse(self.messages())
        self.assertTrue(api.razbor_tick(at("09:00")))
        self.assertEqual(set(self.messages()), {101, 104, -200})
        self.restart()
        self.assertFalse(api.razbor_tick(at("09:01")))
        self.assertTrue(api.alerts_tick(at("09:01")))
        self.assertEqual(set(self.messages()), {101})
        self.restart()
        self.assertFalse(api.alerts_tick(at("09:02")))
        self.assertFalse(self.messages())

    def test_morning_announcement_private_only_and_not_stale(self):
        fresh = dict(id="pregame", at=DAY + "T10:00:00+05:00", text="Сегодня матч", button="Прогноз", frag="#game")
        old = dict(fresh, id="old", at=PREV + "T10:00:00+05:00", text="Вчера")
        Path(api.NEWS).write_text(json.dumps([old, fresh]), encoding="utf8")
        api.news_tick(at("09:59:59"))
        self.assertFalse(self.messages())
        api.news_tick(at("10:00"))
        messages = [c.kwargs for c in api.tg.call_args_list]
        recipients = [m["chat_id"] for m in messages if m["text"] == fresh["text"]]
        self.assertCountEqual(recipients, [101, 102, 104, 105])
        self.assertFalse(any(m["text"] == "Вчера" for m in messages))
        self.assertTrue(all(m["chat_id"] == 101 for m in messages if m["text"] != fresh["text"]))
        self.restart()
        api.news_tick(at("10:05"))
        self.assertFalse(self.messages())

    def photo_fixture(self):
        source = Path(__file__).with_name("news.json")
        item, = [x for x in json.loads(source.read_text(encoding="utf8")) if x["id"] == "2027-new-year"]
        self.assertNotIn("text", item)  # старый процесс пропускает открытку
        self.assertEqual(item["caption_html"].count("<b>"), 2)
        self.assertIn("победной шайбы", item["caption_html"])
        path = Path(api.NEWS)
        path.write_text(json.dumps([item, item]), encoding="utf8")
        name = "news-" + item["id"] + ".png"
        path.with_name(name).write_bytes(source.with_name(name).read_bytes())
        self.now = datetime.fromisoformat(item["at"]).timestamp()
        return item

    def test_photo_once_private_even_for_two_ticks_and_restart(self):
        item = self.photo_fixture()
        subs = dict(api.load("subs"))
        subs.update({"-200": {"on": True}, "0101": {"on": True}, "106": {"remind_only": True}})
        self.store("subs", subs)
        api.news_tick(self.now - 1)
        api.news_tick(self.now + 6 * 3600)
        api.tg.assert_not_called()
        with api.ThreadPoolExecutor(2) as ex:
            list(ex.map(api.news_tick, [self.now, self.now]))
        calls = api.tg.call_args_list
        self.assertCountEqual([c.kwargs["chat_id"] for c in calls], [101, 102, 104, 105])
        for call in calls:
            self.assertEqual(call.args, ("sendPhoto",))
            self.assertEqual(call.kwargs["caption"], item["caption_html"])
            self.assertEqual(call.kwargs["parse_mode"], "HTML")
            self.assertTrue(call.kwargs["disable_notification"])
        form, mime = api._tg_payload(calls[0].kwargs)
        self.assertIn("multipart/form-data", mime)
        self.assertIn(item["caption_html"].encode(), form)
        self.assertIn(Path(api.NEWS).with_name("news-2027-new-year.png").read_bytes(), form)
        self.restart()
        api.news_tick(self.now + 65)
        api.tg.assert_not_called()
        self.assertEqual(api.news_status(item), dict(id=item["id"], at=item["at"],
                                                    sent=True, targets=4, attempted=4, confirmed=4))
        self.assertEqual(len(api.load("delivery")["rows"]), 1)
        self.assertEqual(len(api.load("botlog")["rows"]), 1)

    def test_photo_restart_skips_unconfirmed_and_new_subscribers(self):
        item = self.photo_fixture()
        key = "news|" + item["id"]
        job = api.delivery_begin(key, ["101", "102", "104"])
        with patch.object(api, "_notify", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                api.deliver_once(job, 101, "", True, None, {})
        self.restart()
        api.tg.side_effect = lambda method, **kw: (dict(ok=False, error_code=400) if kw["chat_id"] == 102
                                                   else self.telegram(method, **kw))
        api.news_tick(self.now + 60)
        self.assertCountEqual([(c.args[0], c.kwargs["chat_id"]) for c in api.tg.call_args_list],
                              [("sendPhoto", 102), ("sendPhoto", 104)])
        self.assertEqual(api.news_status(item)["attempted"], 3)
        self.assertEqual(api.news_status(item)["confirmed"], 1)
        self.assertEqual(api.BOTLOG[-1]["fail"], 2)
        self.restart()
        api.news_tick(self.now + 120)
        api.tg.assert_not_called()

    def test_unapproved_bytes_do_not_consume_photo_or_send_text(self):
        item = self.photo_fixture()
        Path(api.NEWS).with_name("news-2027-new-year.png").write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            api.news_tick(self.now)
        api.tg.assert_not_called()
        self.assertFalse(api.news_status(item)["sent"])

    def test_calendar_uses_moscow_kickoff_for_away_game(self):
        ical = api.ics_text().replace("\r\n ", "")
        self.assertIn("DTSTART:20261216T163000Z", ical)
        self.assertIn("SUMMARY:Ак Барс — Салават Юлаев", ical)
        self.assertIn("в гостях", ical)
        button = self.command("/calendar")["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(button["url"], APP + "/api/public/calendar.ics")

    def test_chat_priority_and_link_after_restart(self):
        with patch.object(api, "chat_cal", return_value=api.calendar()):
            api.chat_invite_tick(at("20:29:59"))
            self.assertFalse(self.messages())
            api.chat_invite_tick(at("20:30"))
            calls = self.messages()
            self.assertEqual(set(calls), {101, 104})
            for msg in calls.values():
                self.assertEqual(msg["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], APP + "/#chat-" + DAY)
            self.restart()
            api.chat_invite_tick(at("20:31"))
            self.assertFalse(self.messages())


if __name__ == "__main__":
    unittest.main()
