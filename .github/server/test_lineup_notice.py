"""Личные уведомления о составе. Telegram и хранилища изолированы от рабочего бота."""
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import lineup_notice

with tempfile.TemporaryDirectory() as _tmp, patch.dict(os.environ, ZV_DATA=_tmp, BOT_TOKEN="test"):
    import api


DAY = "2026-12-16"
KICK = int(datetime(2026, 12, 16, 14, 30, tzinfo=timezone.utc).timestamp())
BASE = dict(ok=True, date=DAY, opp="Ак Барс", home=False, kickoff=KICK, at=KICK - 3600,
            src="hcsu61", sources=["hcsu61", "khl"], revision=1, changes=[])
GROUPS = dict(g=["Семен Вязовой", "Иван Бочаров"],
              f=[["Егор Сучков", "Вадим Шипачев", "Данил Алалыкин"]],
              d=[["Ярослав Цулыгин", "Евгений Кулик"]])
ROSTER = GROUPS["g"] + GROUPS["f"][0] + GROUPS["d"][0]
FIRST = dict(BASE, **GROUPS, cap={"Вадим Шипачев": "К", "Евгений Кулик": "А"})
SECOND = dict(FIRST, revision=2, changes=["В заявке — Никита Зоркин вместо Евгения Кулика"],
              d=[["Ярослав Цулыгин", "Никита Зоркин"]], cap={"Вадим Шипачев": "К"})


class LineupNotice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.subs = {"101": dict(on=True, events_sal=["lineup"]), "102": dict(on=True, events_sal=["lineup"]),
                     "103": dict(on=True, events_toros=["lineup"]), "104": dict(on=False, events_sal=["lineup"]),
                     "105": dict(on=True, fav=["Егор Сучков"]), "-1": dict(on=True, events_sal=["lineup"])}
        for p in (patch.dict(os.environ, ZV_OWNER_ID="101"), patch.object(api, "TOKEN", "test"),
                  patch.object(api, "APP", "https://test.invalid"), patch.object(api, "DATA", tmp.name),
                  patch.object(api, "BOTLOG", []), patch.object(api, "_cache", {"subs": self.subs, "groups": {"-1": {"on": True}}}),
                  patch.object(api, "tg", side_effect=self.telegram),
                  patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("network"))):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def telegram(method, **params):
        return {"ok": True, "result": {"message_id": params.get("message_id") or 7000 + params["chat_id"]}}

    def calls(self, method="sendMessage"):
        return {c.kwargs["chat_id"]: c.kwargs for c in api.tg.call_args_list if c.args[0] == method}

    def test_full_text(self):
        body = lineup_notice.text(FIRST)
        for fragment in ("16.12.2026", "19:30 по Уфе", "«Ак Барс» — «Салават Юлаев»", "Вратари",
                         "1. Егор Сучков · Вадим Шипачев (К) · Данил Алалыкин", "Евгений Кулик (А)", "КХЛ"):
            self.assertIn(fragment, body)
        self.assertEqual(body.count("@hcsu61"), 1)
        self.assertNotIn("Стартовый", body)
        self.assertIn("«Салават Юлаев» — «Ак Барс»", lineup_notice.text(dict(FIRST, home=True)))
        self.assertIn(SECOND["changes"][0], lineup_notice.text(SECOND))

    def test_flat_roster_and_partial_groups(self):
        flat = dict(BASE, src="khl", sources=["khl", "greenmachine", "kazanskiysport"],
                    roster=ROSTER, starters=["Иван Бочаров"])
        body = lineup_notice.text(flat)
        self.assertIn("Стартовый состав\nИван Бочаров", body)
        self.assertIn("без разбивки по звеньям", body)
        self.assertIn("БО Хоккей", body)
        self.assertIn("@greenmachine_blog", body)
        self.assertNotIn("Нападающие", body)
        units = dict(GROUPS, d=[])
        body = lineup_notice.text(dict(flat, units=units, starters=[]))
        self.assertIn("Нападающие\n1. Егор Сучков · Вадим Шипачев", body)
        self.assertIn("Также в заявке", body)
        self.assertNotIn("Стартовый", body)
        for name in ROSTER:
            self.assertEqual(body.count(name), 1)
        self.assertEqual(lineup_notice.text(dict(FIRST, units=units)), lineup_notice.text(FIRST))

    def test_length_preserves_names_and_source(self):
        changes = ["В заявке — " + "Игрок " * 60] * 15
        lineup_notice.send(api, FIRST)
        api.tg.reset_mock()
        lineup_notice.send(api, dict(SECOND, changes=changes))
        full = self.calls("editMessageText")[101]["text"]
        self.assertLessEqual(len(full.encode("utf-16-le")), 4096 * 2)
        self.assertLessEqual(len(self.calls()[101]["text"].encode("utf-16-le")), 800 * 2)
        self.assertIn("Никита Зоркин", full)
        self.assertIn("@hcsu61", full)
        self.assertIn("Все изменения — в приложении", full)

    def test_audience_receipts_and_restart(self):
        summary = lineup_notice.send(api, FIRST)
        self.assertEqual(summary, dict(revision=1, total=2, ok=2, fail=0, edited=0))
        self.assertEqual(set(self.calls()), {101, 102})
        self.assertEqual(api.tg.call_count, 2)
        for uid, params in self.calls().items():
            self.assertEqual(params["disable_notification"], uid != 101)
            self.assertEqual(params["text"], lineup_notice.text(FIRST))
            button = params["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(button["text"], "Открыть состав")
            self.assertEqual(button["web_app"]["url"], "https://test.invalid/#lineup-" + DAY)
        self.assertIn("Telegram принял", api.check_message("102")[0])
        self.assertEqual(api.load("delivery")["rows"][0]["kind"], "lineup")
        api._cache.pop("lineup_notices")
        self.assertEqual(lineup_notice.send(api, FIRST), summary)
        self.assertEqual(api.tg.call_count, 2)
        self.assertEqual(len(api.BOTLOG), 1)

    def test_edit_original_and_notify_only_current_audience(self):
        self.subs.pop("101")  # владелец получает заявку и без подписки
        lineup_notice.send(api, FIRST)
        api._cache.pop("lineup_notices")
        api.tg.reset_mock()
        self.subs["102"]["on"] = False
        self.subs["103"]["events_sal"] = ["lineup"]
        summary = lineup_notice.send(api, SECOND)
        self.assertEqual((summary["edited"], summary["ok"]), (1, 2))
        self.assertEqual(set(self.calls("editMessageText")), {101})
        edit = self.calls("editMessageText")[101]
        self.assertEqual(edit["message_id"], 7101)
        self.assertEqual(edit["text"], lineup_notice.text(SECOND))
        self.assertEqual(set(self.calls()), {101, 103})
        self.assertIn(SECOND["changes"][0], self.calls()[101]["text"])
        self.assertNotIn("Нападающие", self.calls()[101]["text"])
        self.assertEqual(edit["reply_markup"], self.calls()[101]["reply_markup"])
        self.assertEqual(self.calls()[103]["text"], lineup_notice.text(SECOND))
        for repeated in (FIRST, SECOND, dict(SECOND, revision=3, src="khl", sources=["khl", "sports"])):
            lineup_notice.send(api, repeated)
        self.assertEqual(api.tg.call_count, 3)
        self.assertEqual(len(api.load("delivery")["rows"]), 2)

    def test_confirmations_and_unordered_names_do_not_notify(self):
        roster = dict(BASE, roster=ROSTER, src="khl")
        lineup_notice.send(api, roster)
        lineup_notice.send(api, dict(roster, revision=2, roster=ROSTER[::-1], sources=["khl", "se"]))
        self.assertEqual(api.tg.call_count, 2)
        lineup_notice.send(api, dict(roster, revision=3, units=GROUPS))
        self.assertEqual(api.tg.call_count, 6)
        groups = dict(GROUPS, f=[GROUPS["f"][0][::-1]], g=GROUPS["g"][::-1])
        lineup_notice.send(api, dict(roster, revision=4, units=groups))
        self.assertEqual(api.tg.call_count, 6)

    def test_deleted_original_and_blocked_chat(self):
        lineup_notice.send(api, FIRST)
        api.tg.reset_mock()

        def reject_edit(method, **params):
            if method == "editMessageText":
                return {"ok": False, "error_code": 400 if params["chat_id"] == 101 else 403}
            return {"ok": True, "result": {"message_id": 9001}}

        api.tg.side_effect = reject_edit
        summary = lineup_notice.send(api, SECOND)
        self.assertEqual((summary["fail"], summary["ok"], summary["edited"]), (1, 1, 0))
        self.assertEqual(set(self.calls()), {101})
        self.assertEqual(self.calls()[101]["text"], lineup_notice.text(SECOND))
        self.assertEqual(api.load("lineup_notices")[DAY]["sent"]["101"], 9001)
        self.assertFalse(self.subs["102"]["on"])
        self.assertIn("403", api.check_message("102")[0])

    def test_timeout_and_missing_receipt_never_resend(self):
        def timeout(method, **params):
            if params["chat_id"] == 101:
                raise TimeoutError("private-chat-id")
            return {"ok": True, "result": {}}

        api.tg.side_effect = timeout
        self.assertEqual(lineup_notice.send(api, FIRST)["fail"], 2)
        api._cache.pop("lineup_notices")
        self.assertEqual(lineup_notice.send(api, FIRST)["fail"], 2)
        self.assertEqual(api.tg.call_count, 2)
        self.assertNotIn("private-chat-id", json.dumps(api.BOTLOG))
        self.assertNotIn("7101", json.dumps(api.BOTLOG))

    def test_edit_confirmed_but_short_notice_not_confirmed(self):
        lineup_notice.send(api, FIRST)
        api.tg.reset_mock()
        api.tg.side_effect = lambda method, **p: ({"ok": False, "error_code": 400, "description": "Bad Request: message is not modified"}
                                                 if method == "editMessageText" else None)
        expected = dict(revision=2, total=2, ok=0, fail=2, edited=2)
        self.assertEqual(lineup_notice.send(api, SECOND), expected)
        self.assertEqual(lineup_notice.send(api, SECOND), expected)
        self.assertEqual(api.tg.call_count, 4)
        self.assertNotIn("Нападающие", self.calls()[101]["text"])
        self.assertEqual(api.load("lineup_notices")[DAY]["sent"]["102"], 7102)

    def test_concurrent_call_and_interruption(self):
        self.subs.update({str(uid): dict(on=True, events_sal=["lineup"]) for uid in range(106, 110)})

        def interrupt(method, **params):
            if params["chat_id"] == 101:
                raise SystemExit()
            return self.telegram(method, **params)

        api.tg.side_effect = interrupt
        with self.assertRaises(SystemExit):
            lineup_notice.send(api, FIRST)
        api._cache.pop("lineup_notices")
        api.tg.side_effect = self.telegram
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: lineup_notice.send(api, FIRST), range(3)))
        self.assertEqual(results, [dict(revision=1, total=6, ok=2, fail=4, edited=0)] * 3)
        self.assertEqual(api.tg.call_count, 6)
        self.assertEqual(len(self.calls()), 6)
        self.assertEqual(len(api.BOTLOG), 1)

    def test_retention_no_audience_and_incomplete_data(self):
        for bad in (dict(FIRST, ok=False), BASE):
            self.assertFalse(lineup_notice.send(api, bad))
        with patch.object(api, "TOKEN", ""):
            self.assertFalse(lineup_notice.send(api, FIRST))
        self.subs.clear()
        with patch.dict(os.environ, ZV_OWNER_ID=""):
            for i in range(10):
                day = (datetime.fromisoformat(DAY) + timedelta(days=i)).date().isoformat()
                self.assertEqual(lineup_notice.send(api, dict(FIRST, date=day))["total"], 0)
        self.assertEqual(len(api.load("lineup_notices")), 8)
        self.assertFalse(lineup_notice.send(api, FIRST))
        api.tg.assert_not_called()
        self.assertFalse(api.BOTLOG)


if __name__ == "__main__":
    unittest.main()
