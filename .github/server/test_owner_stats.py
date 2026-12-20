"""Автономные проверки агрегатов владельца: python3 .github/server/test_owner_stats.py."""
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import owner_stats

with tempfile.TemporaryDirectory() as _data, patch.dict(os.environ, {
        "ZV_DATA": _data, "ZV_PAGE": os.path.join(_data, "index.html"), "BOT_TOKEN": "offline"}):
    import api


DAY = "2026-12-16"
NOW = int(datetime.fromisoformat(DAY + "T20:00:00+05:00").timestamp())
PRIVATE = "персональная строка"
UID = "776655443322"


class OwnerStats(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.page = self.root / "index.html"
        self.page.write_text('const APP_VERSION="1.115.183";\nconst CAL=[];\nconst NAT=[];\n', encoding="utf8")
        for key, value in {
            "DATA": str(self.root), "PAGE": str(self.page), "_cache": {},
            "_BOT_T0": NOW - 900, "RUN_VERSION": "1.115.182", "BOT_SETUP": {},
            "_cal": {"mtime": 0, "games": {}}, "_nat": {"mtime": 0, "games": {}},
            "LIVE": {"on": False}, "TL": {k: {"on": False} for k in api.TEAMS},
            "_t_next": {}, "_t_games": {}, "CHAT_SEEN": {},
        }.items():
            stack.enter_context(patch.object(api, key, value))
        self.games = {}
        self.season = {}
        stack.enter_context(patch.object(api, "calendar", return_value=self.games))
        stack.enter_context(patch.object(api, "season_team", side_effect=lambda k: self.season.get(k, {})))
        # Даже пустой кэш не должен приводить к обновлению источников, запросу в
        # Telegram, запуску Git или записи в рабочие хранилища.
        self.blocked = []
        for obj, func in ([(api, name) for name in ("fetch", "tg", "save", "team_sched", "teams_public",
                                                    "bot_status", "read_sources", "farm_ko")]
                          + [(api.urllib.request, "urlopen"), (api.subprocess, "run")]):
            self.blocked.append(stack.enter_context(patch.object(obj, func, side_effect=AssertionError(func))))

    def read(self):
        result = owner_stats.snapshot(api, NOW)
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        self.assertNotIn(PRIVATE, encoded)
        self.assertNotIn(UID, encoded)
        for blocked in self.blocked:
            blocked.assert_not_called()
        return result

    def test_idle_without_setup(self):
        api.LIVE.update(d=DAY, us=1, them=2, period=3, fin=True, goals=[{"who": PRIVATE}])
        result = self.read()
        self.assertEqual(result["health"], {"ok": True, "games": 0, "uptime": 900})
        self.assertEqual(result["version"], "1.115.183")
        self.assertEqual(result["bot_version"], "1.115.182")
        self.assertEqual(result["telegram_setup"], {"checked": None, "webhook": None, "commands": None, "menu": None})
        self.assertIsNone(result["users"]["delta"])
        self.assertEqual(result["delivery"], [])
        self.assertFalse(result["priority"])
        self.assertEqual(set(result["teams"]), {"sal", "toros", "tolpar", "nat"})
        for team in result["teams"].values():
            self.assertFalse(team["live"] or team["fin"] or team["on"])
            self.assertIsNone(team["us"])
            self.assertIsNone(team["age"])
            self.assertIsNone(team["chat"])
            self.assertIsNone(team["next"])
            self.assertFalse(team["sources"])

    def test_counts_and_issues_are_aggregated(self):
        api.BOT_SETUP.update(webhook=True, commands=False, menu=True, checked=NOW-810, url=PRIVATE)
        api._cache.update(
            names={UID: PRIVATE, "2": "A", "3": "B"},
            subs={UID: {"on": True}, "2": {"on": True, "goals": False}, "3": {"on": False}},
            groups={UID: {"on": True, "name": PRIVATE}, "4": {"on": False}}, leagues={UID: PRIVATE},
            game={UID: {"picks": {DAY: PRIVATE}}, "2": {"picks": {}}, "3": {"picks": {DAY: {}}}},
            monitor={"counts": {"2026-12-15": 3}, "last_alert": NOW-30, "issues": [
                "Торос — расходятся источники", "Есть сообщения без подтверждения Telegram · /delivery",
                "Не создана резервная копия · " + PRIVATE, UID]})
        result = self.read()
        self.assertEqual(result["users"], dict(opened=3, subscribers=2, online=1, delta=-1, players=2,
                                               leagues=1, groups=1, forecasts=[{"d": DAY, "count": 2}]))
        self.assertEqual(result["telegram_setup"], dict(checked=NOW-810, webhook=True, commands=False, menu=True))
        self.assertEqual(result["last_alert"], NOW-30)
        self.assertEqual(result["issues"], ["Торос — расходятся источники",
                                           "Есть сообщения без подтверждения Telegram · /delivery",
                                           "Не создана резервная копия", "Предупреждение мониторинга"])

    def test_live_and_chat_privacy(self):
        self.games[DAY] = dict(o="Ак Барс", kickoff=NOW-1200, home=True)
        api.LIVE.update(on=True, d=DAY, o="Ак Барс", home=True, kickoff=NOW-1200,
                        us=0, them=0, period=1, ts=NOW-4, intermission=True,
                        activity=NOW-30, clock=1200, goals=[], pens=[], sync="agree",
                        source="Спорт-Экспресс", sources=[
                            {"name": "Спорт-Экспресс", "score": "0:0", "period": 1, "break": True, "secret": UID},
                            {"name": "AllHockey", "score": "0:0", "period": 1, "break": True},
                            {"name": PRIVATE, "score": "0:0"}])
        api._cache["chat-" + DAY] = {"msgs": [{"tx": PRIVATE, "id": UID}, {"hid": "del"}, {"held": True}]}
        api.CHAT_SEEN[DAY] = {UID: NOW-1, "old": NOW-66}
        api.TL["toros"] = dict(on=True, d=DAY, o="Рубин", us=2, them=1, wait=True,
                               kickoff=NOW-1300, period=2, ts=NOW-301, fallback=True, score_only=True,
                               source="AllHockey", sync="conflict", conflict_since=NOW-125)
        api.TL["tolpar"] = dict(on=True, d=DAY, o="Ладья", kickoff=NOW+1600, us=0, them=0, period=0)
        api.TL["nat"] = dict(on=True, d=DAY, o="Казахстан", us=3, them=2, period=4,
                             ts=NOW-900, x="ОТ", fin=True, source="ФХР")
        result = self.read()
        self.assertTrue(result["priority"])
        sal, tor, tol, nat = [result["teams"][k] for k in ("sal", "toros", "tolpar", "nat")]
        self.assertTrue(sal["intermission"] and sal["live"])
        self.assertEqual((sal["age"], sal["activity"], sal["clock"]), (4, NOW-30, 1200))
        self.assertEqual(sal["us"], 0)
        self.assertEqual(sal["sync"], "agree")
        self.assertEqual(len(sal["sources"]), 2)
        self.assertTrue(sal["sources"][0]["break"])
        self.assertTrue(sal["chat"]["open"])
        self.assertEqual((sal["chat"]["total"], sal["chat"]["now"]), (1, 1))
        self.assertTrue(tor["fallback"] and tor["score_only"] and tor["stale"] and tor["live"])
        self.assertEqual((tor["source"], tor["sync"], tor["conflict_since"]), ("AllHockey", "conflict", NOW-125))
        self.assertTrue(tor["muted"] and tol["muted"])
        self.assertFalse(tol["live"])
        self.assertIsNone(tol["us"])
        self.assertEqual(tol["next"]["kickoff"], NOW+1600)
        self.assertTrue(nat["fin"])
        self.assertFalse(nat["muted"] or nat["stale"] or nat["live"])
        self.assertIsNone(nat["chat"])
        self.assertEqual(nat["x"], "ОТ")
        api.LIVE["fin"] = True
        after = self.read()
        self.assertFalse(after["priority"] or after["teams"]["toros"]["muted"])

    def test_cached_schedule_without_network(self):
        self.games["2026-12-18"] = dict(o="Адмирал", home=True, kickoff=NOW+172800)
        self.season["toros"] = {"2026-12-1" + str(i): dict(o="Рубин", home=False, msk="17:00") for i in range(6, 10)}
        self.season["tolpar"] = {"2026-12-17": dict(o="Ладья", home=False, msk="")}
        api._t_games["toros"] = ([dict(d="2026-12-17", o="Рубин", kickoff=NOW+86400)],
                                 [dict(d=DAY, o="Рубин", us=0, them=2)])
        api._t_next["toros"] = (NOW-1805, dict(d="2026-12-17", o="Рубин", kickoff=NOW+86000))
        with patch.object(api, "nat_calendar", return_value={"2026-12-20": dict(o="Казахстан", kickoff=NOW+345600)}):
            teams = self.read()["teams"]
        self.assertEqual(teams["toros"]["next"]["kickoff"], NOW+86000)
        self.assertEqual(teams["toros"]["sched"][1]["kickoff"], api.ko_at("2026-12-18", "17:00"))
        self.assertEqual(teams["tolpar"]["next"]["o"], "Ладья")
        self.assertIsNone(teams["tolpar"]["next"]["kickoff"])
        self.assertEqual(teams["nat"]["next"]["o"], "Казахстан")
        self.assertEqual(teams["sal"]["next"]["o"], "Адмирал")

    def test_delivery_is_stable_and_does_not_expose_users(self):
        rows = [dict(t=NOW-i, team="sal", kind="start", title=PRIVATE, ok=[UID], failed={}) for i in range(20, 1, -1)]
        rows += [dict(t=NOW, team="groups", title=PRIVATE, ok=[UID], failed={"2": "429 " + UID}),
                 dict(t=NOW, team="toros", kind="goal", title=PRIVATE, ok=["4"], failed={
                     UID: "нет подтверждения Telegram: ConnectionResetError",
                     "2": "ConnectionResetError: " + PRIVATE, "3": "Forbidden " + UID})]
        api._cache["delivery"] = {"rows": rows}
        records = self.read()["delivery"]
        self.assertEqual(len(records), 10)
        batch = records[0]
        self.assertEqual((batch["team"], batch["kind"], batch["ok"], batch["fail"], batch["n"]),
                         ("toros", "goal", 1, 3, 4))
        self.assertEqual(batch["errors"], [{"reason": "Сброс соединения", "count": 2},
                                            {"reason": "Отправка запрещена", "count": 1}])
        self.assertRegex(batch["id"], "^[0-9a-f]{24}$")
        self.assertEqual(records[1]["team"], "groups")
        rows.append(dict(rows[-1]))
        update = owner_stats.deliveries(api)
        self.assertEqual(batch["id"], update[1]["id"])
        self.assertNotEqual(batch["id"], update[0]["id"])
        self.assertEqual(update, self.read()["delivery"])
        rows.extend(dict(t=NOW + i, team="sal", kind="final", ok=[UID], failed={}) for i in range(1, 10))
        self.assertEqual(owner_stats.deliveries(api)[-1]["id"], update[0]["id"])

    def test_backup_snapshot_count_without_contents(self):
        self.assertEqual(self.read()["backup"], dict(last=None, today=False, count=0, limit=14))
        directory = self.root / "snapshots"
        directory.mkdir()
        for filename in (DAY + ".zip", "2026-12-15.zip", DAY + ".zip.tmp", "private.zip"):
            (directory / filename).write_text(PRIVATE)
        (directory / "2026-12-12.zip").mkdir()
        api._cache["monitor"] = {"day": DAY, "backup": NOW-3600}
        self.assertEqual(self.read()["backup"], dict(last=NOW-3600, today=True, count=2, limit=14))
        (directory / (DAY + ".zip")).unlink()
        self.assertFalse(self.read()["backup"]["today"])


if __name__ == "__main__":
    unittest.main()
