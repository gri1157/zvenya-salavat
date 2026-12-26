"""Финальная сирена, сводки, серия и очки. Только временные файлы и имитация Telegram."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as _tmp, patch.dict(os.environ, ZV_DATA=_tmp, BOT_TOKEN="test", ZV_OWNER_ID=""):
    import api


DAY = "2026-12-04"
KICK = datetime(2026, 12, 4, 19, tzinfo=api.UFA).timestamp()
GAME = dict(home=True, kickoff=KICK, o="Амур")
MORNING = KICK + 14 * 3600


class Postgame(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sent, self.errors = [], {}
        d = Path(folder.name)
        for target in (
            patch.multiple(api, TOKEN="test", APP="https://example.test", DATA=str(d),
                           PAGE=str(d / "index.html"), RESULTS=str(d / "results.json"), RAZBOR=str(d / "razbor.json"),
                           BOT_NAME={"v": "test_bot"}, BOTLOG=[], LIVE={}, _cache={}, _tie_try={},
                           _so=dict(mtime=0, sos={}, games={}), _res=dict(mtime=0, data={}), tg=self.telegram),
            patch.object(api.time, "sleep"),
            patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Выход в сеть")),
        ):
            target.start()
            self.addCleanup(target.stop)
        api.load("subs").update({
            "1": dict(on=True, events_sal=["final"]),
            "2": dict(on=True, events_sal=["period"]),
            "3": dict(on=True, events_sal=["recap"]),
            "4": dict(on=False),
            "5": dict(on=True, goals=False),
        })
        api.load("groups")["-10"] = dict(on=True)
        for name in ("subs", "groups"):
            api.save(name)

    def telegram(self, method, **msg):
        self.assertEqual(method, "sendMessage")
        self.sent.append(msg)
        return self.errors.get(msg["chat_id"], {"ok": True, "result": {"message_id": len(self.sent)}})

    def texts(self, user):
        return [m["text"] for m in self.sent if m["chat_id"] == user]

    def wire(self, uid, index=0):
        msg = [m for m in self.sent if m["chat_id"] == uid][index]
        return json.loads(api._tg_payload(msg)[0])

    def test_stats_columns_and_one_request(self):
        game = dict(GAME, home=False)
        rows = [("0:1", 89, "Автор", True, 1, 0)]
        snaps = {str(n): {k: [n * 2, n] for k, _, _ in api.PER_ROWS} for n in (1, 2, 3)}
        final = dict(stats=snaps["3"], period=3)
        for _ in range(2):
            api.period_final(DAY, game, dict(snap=snaps), final, rows, 1, 0, KICK + 7000, False)
            api._cache.clear()
        self.assertEqual([len(self.texts(x)) for x in (2, 3, -10)], [1, 1, 2])
        part = self.wire(2)["text"]
        self.assertIn("За 3-й период\n🎯  1:2 ", part)
        self.assertIn("С начала матча\n🎯  3:6 ", part)
        msg = self.wire(3)
        self.assertEqual(msg["text"], self.wire(-10, 1)["text"])
        self.assertTrue(msg["text"].startswith("📊 Статистика матча\n0 Амур\n1 Салават Юлаев"))
        self.assertIn("0:1 3-й период", msg["text"])
        for icon in ("🎯", "⛔", "⚡", "🔄", "💥", "🛡️"):
            self.assertEqual(msg["text"].count(icon), 4)
        quote, = [e for e in msg["entities"] if e["type"] == "expandable_blockquote"]
        start = quote["offset"] * 2
        block = msg["text"].encode("utf-16-le")[start:].decode("utf-16-le")
        self.assertTrue(block.startswith("По периодам\n1-й период"))
        self.assertEqual(quote["length"], len(block.encode("utf-16-le")) // 2)

    def test_farm_columns_home_and_away(self):
        for key in ("toros", "tolpar"):
            name = api.TEAMS[key]["name"]
            for home in (True, False):
                rec = dict(home=home, o="Амур")
                data = {str(i): dict(goals=[int(i == 1), 0], sog=[4, 1], fo=[1, 2],
                                     pim=[2, 0], blk=[7, 1], hit=[6, 2]) for i in (1, 2, 3)}
                per = api.period_stats(data, home)
                with patch.object(api, "optional_notice") as send, patch.object(
                        api.day_details.cards, "public", side_effect=AssertionError("Лишний запрос")) as fetch:
                    api.more_notices(key, rec, dict(period=3, code="finished"), dict(fin=False), [], [],
                                     int(home), int(not home), KICK, False, per, DAY)
                fetch.assert_not_called()
                send.assert_called_once()
                wire = json.loads(api._tg_payload(dict(text=send.call_args.args[2]))[0])
                text = wire["text"]
                clubs = [name, "Амур"] if home else ["Амур", name]
                self.assertIn(f"1 {clubs[0]}\n0 {clubs[1]}", text)
                self.assertIn("🎯 12:3 ", text)
                self.assertIn("🛡️ 21:3 ", text)
                self.assertIn("1:0 3-й период", text)
                self.assertNotIn("Голы в большинстве", text)

    def test_botcheck_recovery(self):
        import io, runpy, contextlib
        from time import time
        from urllib.error import HTTPError, URLError
        st = dict(now=time(), started=time(), sent=[dict(t=time(), ok=1, fail=0, text="hidden", err=["private"])],
                  checks=[dict(ok=True, name="Статистика")])
        # При смене процесса 24.12 шлюз отдал 502 за несколько секунд до готовности.
        for key, failures, reads in (
            ("ready", [], 1), ("missing", [], 1), ("stale", [], 1), ("delivery", [], 1),
            ("ready", [502], 2), ("ready", [503, 504], 3),
            ("ready", [URLError(ConnectionRefusedError()), TimeoutError()], 3),
            ("missing", [502], 2), ("forbidden", [403], 1), ("down", [502, 502, 502], 3),
        ):
            state = json.loads(json.dumps(st))
            if key == "missing":
                state["checks"][0]["ok"] = False
            if key == "stale":
                state["now"] -= 300
            if key == "delivery":
                state["sent"][0].update(ok=0, fail=1)
            out = io.StringIO()
            replies = [HTTPError("https://example.test", e, "private", {}, None)
                       if isinstance(e, int) else e for e in failures]
            replies.append(io.BytesIO(json.dumps(state).encode()))
            with patch("sys.argv", ["botcheck.py", "https://example.test"]), \
                    patch("urllib.request.urlopen", side_effect=replies) as get, patch("time.sleep") as wait, \
                    patch("subprocess.run") as git, contextlib.redirect_stdout(out):
                git.return_value.stdout = str(int(time()))
                script = str(Path(__file__).with_name("botcheck.py"))
                if key == "ready":
                    runpy.run_path(script)
                else:
                    with self.assertRaises(SystemExit) as result:
                        runpy.run_path(script)
                    self.assertTrue(result.exception.code)
                self.assertEqual(get.call_count, reads)
                self.assertEqual(wait.call_count, reads - 1)
                for args, _ in get.call_args_list:
                    self.assertEqual(args[0].get_method(), "GET")
                    self.assertEqual(args[0].full_url, "https://example.test/api/public/status")
                self.assertNotRegex(out.getvalue(), 'hidden|private')
                self.assertFalse(self.sent)

    def test_final_and_private_points(self):
        for uid, gf in [("1", 3), ("4", 2), ("5", 4)]:
            api.load("game")[uid] = {"picks": {DAY: dict(gf=gf, ga=gf - 1, w="S")}}
        api.final_whistle(DAY, dict(GAME, home=False), 3, 2, "ОТ", ["Сучков"])
        self.assertIn("Амур 2:3 Салават Юлаев (ОТ)", self.texts(1)[0])
        self.assertIn("генменеджер — 150 очков", self.texts(1)[1])
        self.assertIn("2 Амур\n3 Салават Юлаев\nВ овертайме", self.wire(1)["text"])
        self.assertIn("+100 Победитель\n+50 Точный счёт", self.wire(1, 1)["text"])
        self.assertIn("+20 Разница", self.wire(5)["text"])
        self.assertIn("Кто лучший", self.texts(1)[2])
        self.assertIn("генменеджер — 120 очков", self.texts(5)[0])
        self.assertEqual(self.texts(2) + self.texts(3) + self.texts(4), [])
        self.assertIn("Лучшие прогнозы", self.texts(-10)[0])

    def test_results_and_receipts_after_restart(self):
        today = datetime.now(api.UFA).date()
        day = lambda n: (today + timedelta(days=n)).isoformat()
        points = dict(gf=2, ga=1, mgr=150, coach=20, agent=1, tot=171)
        api.load("pids").update({"1": "p", "4": "q", "5": "r"})
        self.errors[5] = {"error_code": 403, "description": "blocked"}
        game = dict(h=1, gf=2, ga=1, o="Амур", s=dict.fromkeys("pqr", points))
        api.announce()
        self.assertFalse(self.sent)
        Path(api.RESULTS).write_text(json.dumps({day(i): game for i in (-5, -1, 1)}), encoding="utf8")
        api.announce()
        self.assertEqual(len(self.texts(1)), 1)
        self.assertIn("171 очко", self.texts(1)[0])
        self.assertIn("342 очка", self.texts(1)[0])
        msg = self.wire(1)["text"]
        self.assertIn("🏆 За матч — 171 очко", msg)
        self.assertIn("150 Генменеджер\n 20 Тренер\n  1 Агент", msg)
        self.assertIn("За сезон  342 очка", msg)
        self.assertFalse(self.texts(4))
        self.assertFalse(api.load("subs")["5"]["on"])
        self.assertEqual(list(api.load("sent")), [day(-1) + "res"])
        api._cache.clear()
        record = next(r for r in api.load("delivery")["rows"] if r["kind"] == "results")
        self.assertEqual((record["ok"], record["failed"]), (["1"], {"5": "blocked"}))
        self.assertNotIn("171", record["title"])
        self.sent.clear()
        # После уточнения состава меняются очки тренера. Сохраняем ту же игровую дату.
        points.update(coach=30, tot=181)
        Path(api.RESULTS).write_text(json.dumps({day(-1): game}), encoding="utf8")
        api._res.update(mtime=0, data={})
        api._cache.clear()
        self.assertEqual(api.results()[day(-1)]["s"]["p"]["tot"], 181)
        api.announce()
        self.assertFalse(self.sent)
        self.assertEqual(api.load("delivery")["rows"].count(record), 1)

    def test_recap_and_shootout_files(self):
        self.assertFalse(api.razbor_tick(MORNING))
        self.assertFalse(api.shootout_tick(MORNING))
        rec = dict(r=[[1, "Сучков", "", 1], [0, "Соперник", "Вязовой", 0]], s=[1, 0])
        game = dict(d=DAY, h=1, o="Амур", gf=3, ga=2, x="Б")
        Path(api.PAGE).write_text("const SOS=" + json.dumps({DAY: rec}) + ";\nconst GAMES="
                                  + json.dumps([game]) + ";\n", encoding="utf8")
        Path(api.RAZBOR).write_text(json.dumps(dict(d=DAY, text="Разбор 3:2", full=True)), encoding="utf8")
        self.assertFalse(api.shootout_tick(MORNING - 60))
        self.assertFalse(api.razbor_tick(MORNING - 60))
        self.assertTrue(api.razbor_tick(MORNING))
        self.assertTrue(api.shootout_tick(MORNING))
        for uid in (3, -10):
            self.assertEqual(len(self.texts(uid)), 2)
            self.assertIn("Разбор 3:2", self.texts(uid)[0])
            self.assertIn("Победный буллит — Сучков", self.texts(uid)[1])
        self.assertTrue(all(not self.texts(n) for n in (1, 2, 4, 5)))
        api._cache.clear()
        self.assertFalse(api.shootout_tick(MORNING + 60))
        Path(api.RAZBOR).write_text(json.dumps(dict(d=DAY, text="Уточнение", full=True)), encoding="utf8")
        self.sent.clear()
        self.assertFalse(api.razbor_tick(MORNING + 60))
        self.assertFalse(self.sent)

    def forecast_status(self, stamp):
        def readonly(*args, **kwargs):
            raise AssertionError("Чтение статуса не должно менять данные")

        with patch.multiple(api, pid_of=readonly, save=readonly,
                            calendar=lambda: {DAY: dict(GAME, deadline=KICK - 600)},
                            ftg=dict, farm_img_list=list, ko_file=dict, season_info=dict,
                            ocr_status=dict, teams_public=lambda now: {}, nat_calendar=dict,
                            live_warnings=lambda now: []), patch.object(api.subprocess, "run", side_effect=OSError):
            result = api.bot_status(stamp)
        checks = [c["ok"] for c in result["checks"] if "закрытые прогнозы" in c["name"]]
        return result["forecast"], checks

    def test_forecast_coverage_and_cutoff(self):
        cutoff = datetime(2026, 12, 5, 15, 40, tzinfo=api.UFA).timestamp()
        pids = api.load("pids")
        pids.update({"1": "first", "2": "second", "4": "extra"})
        for uid in ("1", "2", "3", "4"):
            day = DAY if uid != "4" else "2026-12-03"
            api.load("game")[uid] = {"picks": {day: {"gf": 2, "ga": 1}}}
        scores = {"first": {"tot": 0}, "second": {}, "extra": {"tot": 33}, "other": {"tot": 5}}
        Path(api.RESULTS).write_text(json.dumps({DAY: {"s": scores}}), encoding="utf8")
        before = dict(d=DAY, closed=3, scored=1, missing=2, sent=False)
        self.assertEqual(self.forecast_status(cutoff - 1), (before, []))
        self.assertEqual(self.forecast_status(cutoff), (before, [False]))
        self.assertNotIn("3", pids)
        api.load("sent")[DAY + "res"] = int(cutoff)
        self.assertEqual(self.forecast_status(cutoff + 60), (dict(before, sent=True), [False]))
        pids["3"] = "third"
        scores.update(second={"tot": 8}, third={"tot": 2})
        Path(api.RESULTS).write_text(json.dumps({DAY: {"s": scores}}), encoding="utf8")
        api._res["mtime"] = 0
        complete = dict(d=DAY, closed=3, scored=3, missing=0, sent=True)
        self.assertEqual(self.forecast_status(cutoff + 120), (complete, [True]))
        self.assertFalse(self.sent)

    def test_forecast_without_picks_or_results(self):
        self.assertEqual(self.forecast_status(KICK), (None, []))
        later = KICK + 2 * 86400
        empty = dict(d=DAY, closed=0, scored=0, missing=0, sent=False)
        self.assertEqual(self.forecast_status(later), (empty, []))
        api.load("game")["1"] = {"picks": {DAY: {"gf": 2, "ga": 1}}}
        self.assertEqual(self.forecast_status(later), (dict(empty, closed=1, missing=1), [False]))
        self.assertFalse(self.sent)

    def test_deciding_shot_is_not_an_overtime_goal(self):
        rows = [("1:0", 3900, "Автор", True, 1, 0)]
        periods = api.sal_period_scores(GAME, rows, (1, 0), True, 4)
        events = []
        glist = api.goals_list(DAY, GAME, {"ast": {"3900|Автор": []}}, rows, events)
        with patch.object(api, "so_winner", return_value=None):
            api.final_whistle(DAY, GAME, 1, 0, "Б", [], glist, periods, events)
        msg = self.wire(1)["text"]
        self.assertIn("0:0 Овертайм", msg)
        self.assertIn("Победный буллит — Автор", msg)
        self.assertNotIn("Голы и передачи", msg)
        self.assertNotIn("65:00", msg)
        for shootout in (True, False):
            goal = api.goal_text(GAME, "🚨 ГОЛ «САЛАВАТА»!", 1, 0, "Автор", 3900, [], shootout=shootout)
            body = json.loads(api._tg_payload({"text": goal})[0])["text"]
            self.assertEqual("Победный буллит" in body, shootout)
            self.assertEqual("в овертайме" in body, not shootout)

    def test_strict_caption_and_text_limits(self):
        for field, limit in [("caption", 1024), ("text", 4096)]:
            for delta in (-1, 0, 1):
                msg = api.col.Notice("Кратко", "Б" * (limit + delta), [])
                wire = json.loads(api._tg_payload({field: msg})[0])
                self.assertEqual(wire[field], "Кратко" if delta > 0 else msg.body)

    def test_penalty_columns(self):
        pen = dict(who="Игрок", served="Партнёр", why="Подножка", min=2, t=1566)
        def render(item):
            msg = api.col.penalty("Удаление", "Амур", item)
            return json.loads(api._tg_payload({"text": msg})[0])["text"]
        self.assertEqual(render(pen), "⛔ Удаление\n«Амур»\n\nИгрок\nОтбывает Партнёр\nПодножка\n\n"
                                      "2 мин Штраф\n26:06 Время матча\n06:06 2-й период")
        self.assertNotIn("мин", render(dict(pen, min=None)))
        self.assertIn("20:00 1-й период", render(dict(pen, t=1200)))

    def test_missing_intermission_and_stat(self):
        for snaps in ({"1": {"sog": [7, 9], "blk": [4, 2]}}, {}):
            with self.subTest(snaps=snaps):
                api.load("delivery_runs").clear()  # независимые сценарии того же матча
                self.sent.clear()
                final = dict(period=3, stats={"sog": [27, 37]})
                rows = [("1:0", 33, "Сучков", True, 1, 0)]
                api.period_final(DAY, GAME, {"snap": snaps}, final, rows, 1, 0, KICK + 7000, False)
                self.assertIn("всего 27:37", self.texts(3)[0])
                self.assertNotIn("Блоки", self.texts(3)[0])
                self.assertNotIn("3-й 27:37", self.texts(3)[0])
                self.assertEqual(api.per_for_app(snaps, rows, (1, 0))["now"]["sog"], [27, 37])
        snaps = {"1": {"blk": [2, None]}, "2": {"blk": [1, 4], "sog": [12, 13]}}
        self.assertEqual(api.per_delta(snaps, 2), {"blk": [None, None], "sog": [None, None]})
        msg = json.loads(api._tg_payload({"text": api.period_text(GAME, 2, snaps, (2, 1))})[0])
        self.assertIn("С начала матча\n🎯 12:13", msg["text"])
        self.assertNotIn("За 2-й период", msg["text"])
        self.assertFalse(any(e["type"] == "expandable_blockquote" for e in msg["entities"]))

    def test_unconfirmed_winner_is_not_an_opponent(self):
        with patch.object(api, "our_surnames", return_value=set()):
            row = dict(fin=True, us=2, them=2, goals=[dict(t=3900, who="Игрок")])
            self.assertFalse(api.fix_tie(DAY, row))
            self.assertEqual((row["us"], row["them"]), (2, 2))
            with patch.object(api, "sm_goals", return_value=[(3900, "Игрок", [])]):
                api.live_set(DAY, GAME, KICK + 9000, 2, 2, 5, [], st={"fin": True})
            self.assertEqual((api.LIVE["us"], api.LIVE["them"]), (2, 2))
            self.assertIsNone(api.LIVE["so"])

    def test_late_winner_and_late_stats(self):
        # В ленте нет победного буллита. Окончательный счёт и затем статистика
        # появляются на отдельных опросах табло. После них данные больше не приходят.
        state = dict(code="finished", home=0, guest=0, type="bullitt")
        se = dict(goals=[], pens=[], period=5, state=state)
        snaps = {str(p): {"sog": [p * 10, p * 9]} for p in (1, 2, 3)}
        api.load("sent")[DAY + "live"] = dict(kick=True, p=5, src="se", goals=[], pdone=3, snap=snaps)
        with patch.object(api, "calendar", return_value={DAY: GAME}), patch.object(api, "extra_sources", return_value={}), \
                patch.object(api, "read_sources", return_value={"СЭ": se}), patch.object(api, "sr_match_id", return_value=None), \
                patch.object(api, "sm_goals", return_value=[]), patch.object(api, "our_surnames", return_value=set()):
            api.live_tick(KICK + 9000)
            self.assertFalse(self.sent)
            state["home"] = 1
            api.live_tick(KICK + 9020)
            self.assertIn("1:0 Амур (Б)", self.texts(1)[0])
            self.assertFalse(self.texts(3))
            se["stats"] = {"sog": [32, 29]}
            api.live_tick(KICK + 9040)
            self.assertIn("ОТ 0:0", self.texts(3)[0])
            self.assertIn("всего 32:29", self.texts(3)[0])
            self.assertIn("0:0 Амур", self.texts(2)[0])
            self.sent.clear()
            api.live_tick(KICK + 9060)
            self.assertFalse(self.sent)
        api._cache.clear()
        api.live_pinned(MORNING)
        self.assertEqual((api.LIVE["us"], api.LIVE["them"], api.LIVE["x"]), (1, 0, "Б"))
        self.assertEqual(api.LIVE["per"]["ps"][-1]["sc"], [0, 0])


if __name__ == "__main__":
    unittest.main()
