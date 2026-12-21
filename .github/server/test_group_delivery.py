"""Доставка в чаты болельщиков. Временные данные, Telegram подменён, сеть запрещена."""
from contextlib import ExitStack
import json
import os
import tempfile
import unittest
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ZV_DATA=tmp, BOT_TOKEN="offline"):
    import api


DAY = "2026-12-16"
BOT = {"id": 441122, "is_bot": True, "username": "offline_bot"}
CHAT = {"id": -778899, "type": "supergroup", "title": "Закрытая тестовая группа"}
CID = str(CHAT["id"])


class GroupDelivery(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        self.now = 1797443283
        self.member = dict(status="member", user=BOT)
        self.permissions = {"can_send_messages": True}
        self.refused = False
        self.messages = []
        for attr, value in (("DATA", folder), ("_cache", {}), ("BOTLOG", []), ("TOKEN", "offline")):
            stack.enter_context(patch.object(api, attr, value))
        stack.enter_context(patch.object(api.time, "time", side_effect=lambda: self.now))
        stack.enter_context(patch.object(api.time, "sleep"))
        stack.enter_context(patch.object(api, "bot_name", return_value=BOT["username"]))
        stack.enter_context(patch.object(api, "configured_owner", return_value=None))
        stack.enter_context(patch.object(api, "_goal_file", return_value=""))
        self.telegram = stack.enter_context(patch.object(api, "tg", side_effect=self.reply))
        network = stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть")))
        self.addCleanup(network.assert_not_called)

    def reply(self, method, **params):
        if method == "getMe":
            return {"ok": True, "result": BOT}
        if method == "getChatMember":
            self.assertEqual(params["user_id"], BOT["id"])
            if self.member is None:
                return {"ok": False, "error_code": 503}
            return {"ok": True, "result": self.member}
        if method == "getChat":
            return {"ok": True, "result": dict(CHAT, permissions=self.permissions)}
        self.assertEqual(method, "sendMessage")
        self.messages.append((params["chat_id"], params["text"]))
        if self.refused and params["chat_id"] == CHAT["id"]:
            return {"ok": False, "error_code": 403, "description": "Forbidden"}
        return {"ok": True, "result": {"message_id": len(self.messages)}}

    def update(self, number, status, date=None, **rights):
        member = dict(status=status, user=BOT, **rights)
        change = dict(chat=CHAT, date=self.now if date is None else date, new_chat_member=member)
        return api.bot_update({"update_id": number, "my_chat_member": change})

    def legacy(self, age=20, **receipt):
        api.load("groups")[CID] = dict(on=False, title=CHAT["title"], ts=self.now - 10)
        row = dict(t=self.now - age, team="groups", ok=[CID], failed={})
        row.update(receipt)
        api.load("delivery")["rows"] = [row]
        api.save("groups")
        api.save("delivery")

    def restart(self):
        self.now += 60
        api._cache.clear()
        api.group_delivery.refresh(api)

    def test_writable_restriction_and_stale_updates(self):
        self.assertEqual(self.update(1, "member")["method"], "sendMessage")
        self.now += 1
        self.assertIsNone(self.update(3, "restricted", is_member=True, can_send_messages=True))
        api._cache.clear()
        self.assertIsNone(self.update(2, "kicked"))
        self.assertIsNone(self.update(4, "left", date=self.now - 1))
        api.push("Удаление", kind="pen")
        self.assertEqual(self.messages, [(CHAT["id"], "Удаление")])

    def test_restore_silently_without_backfill_or_duplicate_goals(self):
        self.update(1, "member")
        api.set_sub("101", True)
        api.push("3:3", kind="goal", goal=(DAY, 3, 3))
        # Работа открылась до запрета, до отправки в группу процесс прервался.
        api.delivery_begin("old", [CID])
        self.now += 1
        self.update(2, "restricted", is_member=True, can_send_messages=False)
        api.push("4:3", kind="goal", goal=(DAY, 3, 4))
        self.now += 1
        self.assertIsNone(self.update(3, "member"))
        self.restart()
        api.group_push("Старое сообщение", delivery_key="old")
        api.push("3:3", kind="goal", goal=(DAY, 3, 3))
        api.push("4:3", kind="goal", goal=(DAY, 3, 4))
        self.now += 1
        api.push("4:4", kind="goal", goal=(DAY, 4, 4))
        self.assertEqual([s for cid, s in self.messages if cid < 0], ["3:3", "4:4"])
        self.assertEqual([s for cid, s in self.messages if cid > 0], ["3:3", "4:3", "4:4"])

    def test_access_change_in_same_second_does_not_resume_old_work(self):
        self.update(1, "member")
        api.delivery_begin("before", [CID])
        self.update(2, "restricted", is_member=True, can_send_messages=False)
        self.update(3, "member")
        api.group_push("Старый период", delivery_key="before")
        api.group_push("Новый период", delivery_key="after")
        self.assertEqual(self.messages, [(CHAT["id"], "Новый период")])
        self.assertNotIn("group_access", api.load("delivery_runs")["after"])

    def test_disabled_or_departed_groups_stay_off(self):
        for status in ("left", "kicked", "manual"):
            with self.subTest(status=status):
                self.legacy()
                if status == "manual":
                    api.load("groups")[CID] = {"on": False}
                    api.save("groups")
                else:
                    self.update(1, status)
                self.restart()
                api.bot_update({"message": {"chat": CHAT, "text": "Обычное сообщение"}})
                self.assertFalse(api.load("groups")[CID]["on"])
                api.push("Удаление", kind="pen")
                self.assertEqual(self.messages, [])

    def test_legacy_requires_earlier_success_for_same_group(self):
        for row in (dict(age=10), dict(age=9), dict(ok=["-2"]),
                    dict(team="sal"), dict(ok=[], failed={CID: "403"})):
            with self.subTest(row=row):
                self.legacy(**row)
                self.restart()
                self.assertFalse(api.load("groups")[CID]["on"])

    def test_legacy_member_requires_confirmed_write_access(self):
        self.legacy()
        self.restart()
        self.telegram.assert_any_call("getMe")
        self.telegram.assert_any_call("getChatMember", chat_id=CHAT["id"], user_id=BOT["id"])
        self.telegram.assert_any_call("getChat", chat_id=CHAT["id"])
        self.assertEqual(self.messages, [])
        api._cache.clear()
        self.assertTrue(api.load("groups")[CID]["on"])
        self.now += 1
        api.push("Новый период", kind="period")
        self.assertEqual(self.messages, [(CHAT["id"], "Новый период")])

    def test_receipt_rotation_keeps_read_only_probe_and_skips_past_events(self):
        self.legacy()
        def missing(method, **params):
            if method in ("getChat", "getChatMember"):
                return {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
            return self.reply(method, **params)
        self.telegram.side_effect = missing
        self.restart()
        first = api.group_delivery.summary(api)["checked"]
        for _ in range(100):
            api.record_delivery("Другая рассылка", "sal", "period", {"101": ""})
        self.assertFalse(any(CID in r["ok"] for r in api.load("delivery")["rows"]))
        api.delivery_begin("before", [CID])
        self.restart()
        summary = api.group_delivery.summary(api)
        self.assertGreater(summary["checked"], first)
        self.assertEqual(summary["active"], 0)
        self.assertEqual(summary["probes"], {"unavailable": 1})
        self.telegram.side_effect = self.reply
        self.restart()
        api.group_push("Старый период", delivery_key="before")
        self.assertEqual(self.messages, [])
        self.assertTrue(api.load("groups")[CID]["on"])
        api.group_push("Новый период", delivery_key="after")
        self.assertEqual(self.messages, [(CHAT["id"], "Новый период")])

    def test_previous_version_proof_requires_same_disable_time(self):
        self.legacy(ok=[])
        g = api.load("groups")[CID]
        g.update(checked=self.now, probe="unavailable", disabled_at=g["ts"])
        g["ts"] += 1
        api.save("groups")
        self.restart()
        self.telegram.assert_not_called()
        g = api.load("groups")[CID]
        g["ts"] = g["disabled_at"]
        api.save("groups")
        self.restart()
        self.assertTrue(api.load("groups")[CID]["on"])
        self.assertEqual(self.messages, [])

    def migration(self, target, actual, writable=True):
        def migrated(method, **params):
            if params.get("chat_id") == CHAT["id"]:
                err = dict(ok=False, error_code=400, description="Bad Request: chat not found")
                if method == "getChat":
                    err["parameters"] = dict(migrate_to_chat_id=target)
                return err
            if method == "getChat":
                return dict(ok=True, result=dict(CHAT, id=actual, permissions={"can_send_messages": writable}))
            return self.reply(method, **params)
        self.telegram.side_effect = migrated

    def test_confirmed_supergroup_only_receives_future_events(self):
        self.legacy()
        target = -1000123456789
        self.migration(target, target)
        api.delivery_begin("before", [CID])
        self.restart()
        self.assertFalse(api.load("groups")[CID]["on"])
        self.assertTrue(api.load("groups")[str(target)]["on"])
        self.assertIsNone(self.update(77, "member"))
        self.assertEqual(api.group_delivery.summary(api)["active"], 1)
        self.restart()
        api.group_push("Прошлый гол", delivery_key="before")
        self.assertEqual(self.messages, [])
        api.group_push("Новый гол", delivery_key="after")
        api.group_push("Новый гол", delivery_key="after")
        self.assertEqual(self.messages, [(target, "Новый гол")])

    def test_migration_cannot_override_membership_or_guess_by_title(self):
        target = -1000123456789
        for proposed, actual, allowed in ((target, target-1, True), (target, target, False),
                                          (123, 123, True), (None, target, True)):
            with self.subTest(proposed=proposed, actual=actual, allowed=allowed):
                self.legacy()
                self.migration(proposed, actual, allowed)
                self.restart()
                self.assertEqual(api.group_delivery.summary(api)["active"], 0)
        self.legacy()
        api.load("groups")[str(target)] = dict(state="left", on=False)
        api.save("groups")
        self.migration(target, target)
        self.restart()
        self.assertFalse(api.load("groups")[str(target)]["on"])
        self.assertEqual(self.messages, [])

    def test_no_restore_on_incomplete_or_negative_confirmation(self):
        member = dict(status="member", user=BOT)
        restricted = dict(status="restricted", user=BOT, is_member=False, can_send_messages=True)
        for user, rights in ((None, self.permissions), (dict(member, user=dict(BOT, id=777)), self.permissions),
                             (dict(member, status="unknown"), self.permissions), (restricted, self.permissions),
                             (member, {}), (member, {"can_send_messages": False})):
            with self.subTest(user=user, rights=rights):
                self.legacy()
                self.member, self.permissions = user, rights
                self.restart()
                self.assertFalse(api.load("groups")[CID]["on"])
                self.assertEqual(self.messages, [])

    def test_confirmed_removal_requires_new_membership_event(self):
        for status in ("left", "kicked"):
            with self.subTest(status=status):
                self.legacy()
                self.member = dict(status=status, user=BOT)
                self.restart()
                self.assertFalse(api.load("groups")[CID]["on"])
                self.member = dict(status="administrator", user=BOT)
                self.restart()
                self.assertFalse(api.load("groups")[CID]["on"])
                self.assertEqual(self.messages, [])
                self.assertEqual(self.update(10, "member")["method"], "sendMessage")
                self.assertTrue(api.load("groups")[CID]["on"])

    def test_restricted_probe_permits_only_bot_with_write_access(self):
        self.legacy()
        self.member = dict(user=BOT, status="restricted", is_member=True, can_send_messages=False)
        self.restart()
        self.assertFalse(api.load("groups")[CID]["on"])
        self.member["can_send_messages"] = True
        self.restart()
        self.assertTrue(api.load("groups")[CID]["on"])
        self.assertEqual(self.messages, [])

    def test_forbidden_waits_for_verification_and_keeps_receipt(self):
        self.update(1, "member")
        self.refused = True
        api.group_push("Отказ", delivery_key="denied")
        self.assertFalse(api.load("groups")[CID]["on"])
        self.assertIn(CID, api.load("delivery")["rows"][-1]["failed"])
        self.refused = False
        api.group_push("Пока нельзя")
        self.restart()
        api.group_push("Отказ", delivery_key="denied")
        self.now += 1
        api.group_push("Уже можно")
        self.assertEqual(self.messages, [(CHAT["id"], "Отказ"), (CHAT["id"], "Уже можно")])

    def test_late_probe_cannot_overwrite_removal(self):
        def delayed(method, **params):
            if method == "getChatMember":
                self.update(2, "kicked")
            return self.reply(method, **params)

        self.update(1, "member")
        self.telegram.side_effect = delayed
        self.restart()
        self.assertFalse(api.load("groups")[CID]["on"])
        self.assertEqual(self.messages, [])

    def test_late_forbidden_cannot_overwrite_new_rights(self):
        def delayed(method, **params):
            if method == "sendMessage":
                self.update(2, "administrator")
            return self.reply(method, **params)

        self.update(1, "member")
        self.telegram.side_effect = delayed
        self.refused = True
        api.group_push("Отказ")
        self.assertTrue(api.load("groups")[CID]["on"])
        self.assertIn(CID, api.load("delivery")["rows"][-1]["failed"])

    def test_summary_only_contains_aggregates(self):
        self.update(1, "member")
        summary = api.group_delivery.summary(api)
        self.assertEqual(summary["active"], 1)
        self.assertIsInstance(summary["states"], dict)
        self.assertEqual(sum(summary["states"].values()), 1)
        raw = json.dumps(summary, ensure_ascii=False)
        for private in (CID, CHAT["title"], str(BOT["id"]), BOT["username"]):
            self.assertNotIn(private, raw)


if __name__ == "__main__":
    unittest.main()
