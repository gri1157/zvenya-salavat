"""Центр владельца. Настоящий HTTP-обработчик на loopback, временные данные и тестовая подпись."""
import hmac
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit


OWNER, USER = 900, 12
TOKEN = "test-owner-local"
STATE, ACTION = "/api/owner/state", "/api/owner/action"
data = tempfile.TemporaryDirectory()
with patch.dict(os.environ, ZV_DATA=data.name, BOT_TOKEN=TOKEN):
    import api
    import owner_center


def signed(uid, offset=0):
    fields = {"query_id": "test", "auth_date": str(int(time.time()) + offset),
              "user": json.dumps({"id": uid, "first_name": "Тест"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    return urlencode(dict(fields, hash=hmac.digest(secret, check.encode(), "sha256").hex()))


def admin(chat=OWNER, sender=OWNER, kind="private"):
    message = {"text": "/admin", "chat": {"type": kind, "id": chat}}
    if sender is not None:
        message["from"] = {"id": sender}
    return api.bot_update({"message": message})


class OwnerCenter(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.day = datetime.now(api.UFA).date().isoformat()
        game = dict(kickoff=time.time() + 1800, deadline=time.time() + 1200, o="Тест", home=True)
        for target in (patch.dict(os.environ, ZV_OWNER_ID=str(OWNER)),
                       patch.object(owner_center, "ENTRY", {}),
                       patch.object(api, "DATA", work.name), patch.object(api, "_cache", {}),
                       patch.object(api, "TOKEN", TOKEN), patch.object(api, "APP", "https://example.invalid"),
                       patch.object(api, "PAGE", os.path.join(work.name, "index.html")),
                       patch.object(api, "calendar", return_value={self.day: game}),
                       patch.object(api, "CHAT_LAST", {}), patch.object(api, "LIVE", {}),
                       patch.object(api, "TL", {k: {} for k in api.TEAMS}),
                       patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Внешняя сеть"))):
            target.start()
            self.addCleanup(target.stop)
        fake = patch.object(api, "tg", return_value={"ok": True, "result": {"message_id": 1}})
        self.sent = fake.start()
        self.addCleanup(fake.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), api.H)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.shutdown)
        answer = admin()
        self.assertEqual(answer["chat_id"], OWNER)
        url = answer["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
        self.assertTrue(url.startswith(api.APP + "/api/owner?open="))
        token, = parse_qs(urlsplit(url).query)["open"]
        self.assertTrue(token)
        self.headers = {"X-Tg-Init": signed(OWNER), "X-Owner-Open": token}

    def request(self, path, body=None, headers=None, method=None, rejected=False):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            hdr = dict(self.headers if headers is None else headers)
            hdr["Content-Type"] = "application/json"
            conn.request(method or ("GET" if body is None else "POST"), path,
                         None if body is None else json.dumps(body), hdr)
            res = conn.getresponse()
            raw = res.read()
            if rejected:
                self.assertEqual(res.status // 100, 4, (path, res.status, raw[:200]))
                return
            self.assertEqual(res.status, 200, (path, raw[:200]))
            return json.loads(raw)
        finally:
            conn.close()

    def command(self, op, **args):
        current = self.request(STATE)
        return dict(op=op, revision=current["revision"], nonce=current["nonce"], **args)

    def act(self, op, **args):
        self.request(ACTION, self.command(op, **args))

    def denied(self, headers, body):
        self.request(STATE, headers=headers, rejected=True)
        self.request(ACTION, body, headers, rejected=True)
        self.sent.assert_not_called()

    def test_ranking_alias(self):
        rows = admin()["reply_markup"]["inline_keyboard"]
        self.assertIn("panel=alias", rows[1][0]["web_app"]["url"])
        uid = str(OWNER)
        api.load("names").update({uid: "Григорий", str(USER): "Иван"})
        api.load("pids").update({uid: "p", str(USER): "q"})
        with patch.object(api, "results", return_value={"day": {"s": {"p": {"mgr": 9, "coach": 2, "agent": -1, "tot": 10}, "q": {"tot": 8}}}}):
            api.load("game")[uid] = {"picks": {"day": {"w": "S"}}}
            with patch.object(api, "deadline_passed", return_value=True):
                doc = api.H.collection(None, "gameseal", {"id": str(USER)})[0]["data"]
                self.assertEqual(doc["order"], {uid: 0})
                self.assertEqual(doc["points"], {uid: {"mgr": 9, "coach": 2, "agent": -1, "tot": 10}})
            before = api.season_table()
            self.denied(dict(self.headers, **{"X-Tg-Init": signed(USER)}), self.command("alias", key="Чужой"))
            self.request(ACTION, self.command("alias", key="<bad>"), rejected=True)
            for value in ("Север", "Игрок 7"):
                self.act("alias", key=value)
                api._cache.pop("control", None)
                self.assertEqual(api.season_table(), [(value, 10, 1), ("Иван", 8, 1)])
                self.assertIn(value, api.table_text())
                self.assertEqual(self.request(STATE)["alias"], value)
                self.assertEqual(api.load("names")[uid], "Григорий")
            self.act("alias", key="")
            self.assertEqual(api.season_table(), before)
            self.sent.assert_not_called()

    def test_admin_only_in_owners_private_chat(self):
        for chat, sender, kind in [(USER, USER, "private"), (USER, OWNER, "private"),
                                   (OWNER, USER, "private"), (OWNER, None, "private"),
                                   (OWNER, OWNER, "group"), (-42, OWNER, "supergroup")]:
            with self.subTest(chat=chat, sender=sender, kind=kind):
                reply = admin(chat, sender, kind) or {}
                self.assertNotIn("/api/owner", json.dumps(reply))
                self.assertNotIn("Панель владельца", reply.get("text", ""))

    def test_init_and_open_are_both_required(self):
        init, opened = self.headers["X-Tg-Init"], self.headers["X-Owner-Open"]
        for label, headers in [
                ("аноним", {}), ("нет подписи", {"X-Owner-Open": opened}),
                ("нет кнопки", {"X-Tg-Init": init}),
                ("другая кнопка", {"X-Tg-Init": init, "X-Owner-Open": opened + "x"}),
                ("подпись повреждена", {"X-Tg-Init": init + "x", "X-Owner-Open": opened}),
                ("устарела", {"X-Tg-Init": signed(OWNER, -1900), "X-Owner-Open": opened}),
                ("из будущего", {"X-Tg-Init": signed(OWNER, 90), "X-Owner-Open": opened}),
                ("другой аккаунт", {"X-Tg-Init": signed(USER), "X-Owner-Open": opened})]:
            with self.subTest(label=label):
                self.denied(headers, self.command("test"))
        api.pro_set(str(USER), "yes")
        self.assertEqual(api.pro_state(str(USER)), "yes")
        self.denied({"X-Tg-Init": signed(USER), "X-Owner-Open": opened}, self.command("test"))

    def test_expired_button_with_fresh_telegram_signature(self):
        body = self.command("test")
        with patch.object(api.time, "time", return_value=time.time() + 1900):
            self.denied({"X-Tg-Init": signed(OWNER), "X-Owner-Open": self.headers["X-Owner-Open"]}, body)

    def test_no_owner_or_owner_changed(self):
        api.load("names")[str(OWNER)] = "Первый"
        for uid in ("", str(USER)):
            body = self.command("test")
            with self.subTest(owner=uid), patch.dict(os.environ, ZV_OWNER_ID=uid):
                self.assertNotIn("/api/owner", json.dumps(admin()))
                self.denied(self.headers, body)

    def test_one_time_nonce_and_revision(self):
        body = self.command("alerts", enabled=False)
        self.request(ACTION, body)
        self.request(ACTION, body, rejected=True)
        fresh = self.command("alerts", enabled=True)
        self.request(ACTION, dict(fresh, nonce=body["nonce"]), rejected=True)
        fresh = self.command("alerts", enabled=True)
        self.request(ACTION, dict(fresh, revision=body["revision"]), rejected=True)
        self.assertFalse(self.request(STATE)["alerts"])

    def test_unknown_actions_and_invalid_values(self):
        for op, args in [("unknown", {}), ("feature", dict(key="unknown", enabled=False)),
                         ("chat", dict(key="nat", enabled=False)), ("alerts", dict(enabled="false")),
                         ("feature", dict(key="board", enabled=0))]:
            with self.subTest(op=op, args=args):
                self.request(ACTION, self.command(op, **args), rejected=True)
        self.assertTrue(self.request(STATE)["features"]["board"])
        self.assertTrue(self.request(STATE)["alerts"])
        self.sent.assert_not_called()

    def test_feature_switches(self):
        api.pro_set(str(USER), "yes")
        expected = dict(board=True, vote=True, recap=True)
        self.assertEqual(self.request(STATE)["features"], expected)
        for key in expected:
            for enabled in (False, True):
                self.act("feature", key=key, enabled=enabled)
                expected[key] = enabled
                self.assertEqual(self.request(STATE)["features"], expected)
                me = self.request("/api/me", headers={"X-Tg-Init": signed(USER)})
                self.assertEqual(me["features"], expected)
                self.assertEqual(me["pro"], "yes")

    def test_prediction_pause_and_resume(self):
        path, headers = "/api/d/game/" + str(USER), {"X-Tg-Init": signed(USER)}
        picks = {"picks": {self.day: {"gf": 2, "ga": 1, "w": "S"}}}
        self.act("feature", key="vote", enabled=False)
        self.request(path, picks, headers, method="PUT", rejected=True)
        self.assertFalse(api.load("game").get(str(USER), {}).get("picks"))
        self.act("feature", key="vote", enabled=True)
        self.assertEqual(self.request(path, picks, headers, method="PUT")["added"], 1)
        self.act("feature", key="vote", enabled=False)
        saved = self.request(path, headers=headers)["data"]["picks"]
        self.assertEqual(saved[self.day]["gf"], 2)

    def test_pause_one_chat_and_resume(self):
        packet, headers = {"d": self.day, "tx": "Вперёд!"}, {"X-Tg-Init": signed(USER)}
        self.act("chat", key="sal", enabled=False)
        self.assertEqual(self.request(STATE)["chats"], dict(sal=False, toros=True, tolpar=True))
        self.request("/api/chat/send", packet, headers, rejected=True)
        self.act("chat", key="sal", enabled=True)
        self.assertTrue(self.request("/api/chat/send", packet, headers)["ok"])
        self.act("chat", key="toros", enabled=False)
        self.assertEqual(self.request(STATE)["chats"], dict(sal=True, toros=False, tolpar=True))

    def test_alerts(self):
        with patch.object(api, "live_warnings", return_value=["Учебное предупреждение"]):
            self.act("alerts", enabled=False)
            api.monitor_tick(time.time())
            self.sent.assert_not_called()
            self.act("alerts", enabled=True)
            api.monitor_tick(time.time())
        self.sent.assert_called_once()
        self.assertEqual(self.sent.call_args.kwargs["chat_id"], OWNER)

    def test_only_new_issues_until_recovery(self):
        t = time.time()
        with patch.object(api, "live_warnings", side_effect=[["А"], ["А"], ["А", "Б"], [], ["А"]]):
            for delta in (0, 1900, 2000, 2010, 3900):
                api.monitor_tick(t + delta)
                api._cache.pop("monitor", None)
        self.assertEqual([call.kwargs["text"].splitlines()[1:] for call in self.sent.call_args_list],
                         [["А"], ["Б"], ["А"]])

    def test_personal_delivery(self):
        api.set_sub(str(USER), True)
        self.act("test")
        self.request(ACTION, self.command("test"), rejected=True)  # лимит личной проверки
        self.sent.assert_called_once()
        self.assertEqual(self.sent.call_args.args[0], "sendMessage")
        self.assertEqual(self.sent.call_args.kwargs["chat_id"], OWNER)

    def test_ack_is_not_a_retry(self):
        api.record_delivery("Тест", "sal", "goal", {str(USER): "TimeoutError"})
        first = self.request(STATE)["delivery"][0]
        self.act("ack", key=first["id"])
        state = self.request(STATE)
        self.assertIn(first["id"], state["ack"])
        self.assertEqual(state["delivery"][0]["fail"], 1)
        self.sent.assert_not_called()

    def test_source_retry_wakes_only_requested_worker(self):
        with patch.object(owner_center, "WAKE_SAL", threading.Event()) as sal, \
                patch.object(owner_center, "WAKE_FARM", threading.Event()) as farm:
            self.act("retry", key="toros")
            self.assertTrue(farm.is_set())
            self.request(ACTION, self.command("retry", key="sal"), rejected=True)
            self.assertFalse(sal.is_set())
        self.sent.assert_not_called()

    def test_backup_contains_saved_data(self):
        api.set_sub(str(OWNER), True)
        self.assertTrue(api.daily_backup(time.time()))
        daily, = Path(api.DATA, "snapshots").glob("*.zip")
        old = daily.read_bytes()
        api.set_sub(str(USER), True)
        self.act("backup")
        self.assertEqual(daily.read_bytes(), old)
        manual, = Path(api.DATA, "manual").glob("*.zip")
        with zipfile.ZipFile(manual) as z:
            self.assertIsNone(z.testzip())
            self.assertTrue(json.loads(z.read("subs.json"))[str(USER)]["on"])
        self.sent.assert_not_called()

    def test_prepare_checks_release_and_only_creates_backup(self):
        api.set_sub(str(USER), True)
        page = Path(api.PAGE)
        page.write_text('const APP_VERSION="0.0.0";')
        self.assertIsNone(self.request(STATE)["rollback"])
        self.request(ACTION, self.command("prepare"), rejected=True)
        version = owner_center.ROLLBACK["version"]
        page.write_text(f'const APP_VERSION="{version}";')
        self.assertEqual(self.request(STATE)["rollback"], owner_center.ROLLBACK)
        self.act("prepare")
        self.assertEqual(api.page_version(), version)
        self.assertEqual(len(list(Path(api.DATA, "manual").glob("*.zip"))), 1)
        self.sent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
