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
        self.assertFalse(api.load("groups")[CID]["on"])
        api.group_delivery.refresh(api)  # Разрешение подтверждено в ту же секунду.
        self.assertTrue(api.load("groups")[CID]["on"])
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

    def test_private_report_only_for_configured_owner(self):
        self.legacy()
        api.group_delivery.WAKE.clear()
        self.addCleanup(api.group_delivery.WAKE.clear)
        def inbox(chat=901, sender=901, bot=False):
            return api.bot_update({"message": {"chat": {"id": chat, "type": "private"},
                                  "text": "/groups", "from": {"id": sender, "is_bot": bot}}})
        self.assertNotIn(CHAT["title"], inbox()["text"])
        with patch.object(api, "configured_owner", return_value="901"):
            for ans in (inbox(902, 902), inbox(902), inbox(sender=902), inbox(bot=True)):
                self.assertNotIn(CHAT["title"], ans["text"])
            self.assertIsNone(api.bot_update({"message": {"chat": dict(CHAT, id=-77), "text": "/groups"}}))
            self.assertNotIn("-77", api.load("groups"))
            self.assertFalse(api.group_delivery.WAKE.is_set())
            reply = inbox()
        self.assertTrue(api.group_delivery.WAKE.is_set())
        self.assertEqual(reply["chat_id"], 901)
        self.assertIn(CHAT["title"], reply["text"])
        self.assertNotIn(CID, reply["text"])
        self.assertTrue(reply["protect_content"])
        self.assertTrue(reply["link_preview_options"]["is_disabled"])
        self.assertFalse(self.messages)
        self.assertFalse(api.load("subs"))

    def test_not_found_then_explicit_removal(self):
        self.legacy()
        def missing(method, **kw):
            if method == "getChatMember":
                return {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
            if method == "getChat":
                return {"ok": False, "error_code": 403, "description": "Forbidden: bot was kicked"}
            return self.reply(method, **kw)
        self.telegram.side_effect = missing
        self.restart()
        self.assertEqual(api.load("groups")[CID]["state"], "kicked")
        self.assertIn("исключён", api.group_delivery.owner_report(api))
        self.telegram.side_effect = self.reply
        self.restart()
        self.assertFalse(api.load("groups")[CID]["on"])
        self.assertFalse(self.messages)

    def test_rejoin_with_general_chat_restrictions(self):
        self.legacy()
        api.load("groups")[CID].update(state="unavailable")
        self.permissions["can_send_messages"] = False
        self.assertIsNone(self.update(1, "member"))
        self.assertFalse(api.load("groups")[CID]["on"])
        self.restart()
        self.assertEqual(api.load("groups")[CID]["state"], "restricted")
        self.permissions["can_send_messages"] = True
        self.restart()
        self.assertTrue(api.load("groups")[CID]["on"])
        self.assertFalse(self.messages)

    def test_unavailable_survives_receipt_rotation_and_rechecks_without_sending(self):
        self.legacy()
        def missing(method, **kw):
            if method in ("getChatMember", "getChat"):
                return {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
            return self.reply(method, **kw)
        self.telegram.side_effect = missing
        self.restart()
        g = api.load("groups")[CID]
        self.assertEqual((g["state"], g["on"]), ("unavailable", False))
        self.assertEqual(g["ts"], g["disabled_at"])
        self.assertIn("не находит", api.group_delivery.owner_report(api))
        api.load("delivery")["rows"].clear()
        api.save("delivery")
        self.telegram.side_effect = self.reply
        self.restart()
        self.assertTrue(api.load("groups")[CID]["on"])
        self.assertEqual(self.messages, [])

    def test_migration_uses_explicit_telegram_response_no_replay(self):
        self.legacy()
        target = -1005432198
        api.load("subs")["222"] = {"on": True}
        api.save("subs")
        api.delivery_begin("old", [CID, str(target)])
        def moved(method, **kw):
            if kw.get("chat_id") == int(CID):
                if method == "getChatMember":
                    return {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
                self.assertEqual(method, "getChat")
                return {"ok": False, "parameters": {"migrate_to_chat_id": target}}
            if method == "getChat":
                return {"ok": True, "result": dict(CHAT, id=target, title="Новая группа", permissions=self.permissions)}
            return self.reply(method, **kw)
        self.telegram.side_effect = moved
        self.restart()
        self.assertEqual(api.load("groups")[CID]["state"], "migrated")
        self.assertFalse(api.load("groups")[str(target)]["on"])
        self.permissions["can_send_messages"] = False
        self.restart()
        self.assertFalse(api.load("groups")[str(target)]["on"])
        self.permissions["can_send_messages"] = True
        self.restart()
        self.assertTrue(api.load("groups")[str(target)]["on"])
        self.assertEqual(api.load("groups")[str(target)]["title"], "Новая группа")
        self.assertFalse(api.load("groups")[CID]["on"])
        self.assertIsNone(self.update(7, "member"))
        api.group_push("Архив", delivery_key="old")
        self.assertFalse(self.messages)
        api.group_push("Новый гол", delivery_key="future")
        self.restart()
        api.group_push("Новый гол", delivery_key="future")
        self.assertEqual(self.messages, [(target, "Новый гол")])
        self.assertEqual(api.load("subs"), {"222": {"on": True}})
        self.assertNotIn("Новая группа", json.dumps(api.group_delivery.summary(api), ensure_ascii=False))

    def test_service_migration_requires_known_source_and_preserves_newer_status(self):
        target = -5566
        change = {"message": {"chat": dict(CHAT, id=target), "migrate_from_chat_id": int(CID)}}
        self.assertIsNone(api.bot_update(change))
        self.assertEqual(api.load("groups"), {})
        self.legacy()
        for invalid in ("-7", 5, int(CID), 0, True):
            self.assertFalse(api.group_delivery.migrate(api, int(CID), invalid))
        api.load("groups")[str(target)] = {"on": False, "state": "left"}
        self.assertIsNone(api.bot_update(change))
        self.assertIsNone(api.bot_update(change))
        self.restart()
        self.assertEqual(api.load("groups")[CID]["state"], "migrated")
        self.assertEqual(api.load("groups")[str(target)]["state"], "left")
        self.assertFalse(self.messages)

    def test_migration_during_send_never_retries_old_notification(self):
        self.update(1, "member")
        target = -12345
        def response(method, **kw):
            self.assertEqual(method, "sendMessage")
            self.assertEqual(kw["chat_id"], int(CID))
            return {"ok": False, "error_code": 400, "parameters": {"migrate_to_chat_id": target}}
        self.telegram.side_effect = response
        api.group_push("Сообщение", delivery_key="first")
        api.group_push("Сообщение", delivery_key="first")
        self.assertEqual(self.telegram.call_count, 1)
        self.assertEqual(api.load("groups")[CID]["state"], "migrated")
        self.assertFalse(api.load("groups")[str(target)]["on"])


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
