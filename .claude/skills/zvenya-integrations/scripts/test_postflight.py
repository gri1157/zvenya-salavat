"""Автономные проверки postflight. Сетевой транспорт подменён во всех тестах."""

import io
import json
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import postflight as pf

VERSION = "1.115.183"
PRIVATE = "НЕ_ВЫВОДИТЬ"


class Postflight(unittest.TestCase):
    def setUp(self):
        stub = patch("urllib.request.build_opener")
        self.addCleanup(stub.stop)
        self.build = stub.start()
        self.health = {"ok": True, "owner_ready": True, "games": 42}
        self.status = {"version": VERSION, "bot_version": VERSION, "now": 200, "started": 100,
                       "ok": True, "backup_today": True, "sent": [], "checks": [],
                       "telegram_setup": {"webhook": True, "commands": True, "checked": 101}}
        self.data = {"health": (200, self.health), "status": (200, self.status), "owner": (403, {})}

    def summary(self):
        return pf.summarize(self.data, VERSION)

    def test_idle_without_send_is_not_failure(self):
        self.assertEqual(self.summary()["exit_code"], 0)
        self.assertEqual(self.summary()["sent"]["since_start"]["rows"], 0)

    def test_start_boundary_and_older_problems(self):
        rows = self.status["sent"]
        rows.append({"t": 99, "ok": 0, "fail": 6})
        rows.append({"t": 100, "ok": 12, "fail": 0})
        result = self.summary()
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["sent"]["before_start"]["fail"], 6)
        self.assertEqual(result["sent"]["since_start"]["ok"], 12)
        rows.append({"t": 199, "ok": 3, "fail": 1})
        self.assertEqual(self.summary()["exit_code"], 2)
        rows.append({"t": 200, "ok": 0, "fail": 3})
        self.assertEqual(self.summary()["exit_code"], 1)
        self.assertIn("batch_without_confirmation", self.summary()["failures"])

    def test_menu_and_server_only_changes(self):
        self.status["telegram_setup"]["menu"] = False
        self.assertEqual(self.summary()["failures"], ["menu"])
        self.status["telegram_setup"]["menu"] = True
        self.status["version_sync"] = {"state": "match"}
        self.assertEqual(self.summary()["warnings"], ["restart_pending"])
        self.status["version_sync"]["state"] = "invalid"
        self.assertIn("invalid_release", self.summary()["failures"])
        self.status["version_sync"]["state"] = "current"
        self.assertEqual(self.summary()["exit_code"], 0)

    def test_still_waiting_for_restart(self):
        self.status["bot_version"] = "1.115.182"
        self.assertEqual(self.summary()["warnings"], ["restart_pending"])
        self.assertEqual(self.summary()["exit_code"], 2)
        self.status["version"] = "1.115.182"
        self.assertEqual(self.summary()["warnings"], ["version_mismatch"])

    def test_missing_and_invalid_are_distinct_from_false(self):
        self.status.update(telegram_setup={}, started="100", sent=[{"t": 100, "ok": 0, "fail": 1}])
        self.health["owner_ready"] = 1
        self.assertEqual(self.summary()["exit_code"], 2)
        self.assertEqual(self.summary()["sent"]["unclassified"], 1)
        self.assertIsNone(self.summary()["flags"]["owner_ready"])
        self.status["telegram_setup"]["webhook"] = False
        self.assertEqual(self.summary()["exit_code"], 1)
        self.assertEqual(self.summary()["failures"], ["webhook"])

    def test_invalid_checks_stale_setup_and_unknown_backup(self):
        self.status.update(backup_today=None, checks=[{}, "?"], sent=[{}, 1, None])
        self.status["telegram_setup"]["checked"] = 99
        self.assertEqual(self.summary()["exit_code"], 2)
        for field in ("checks_unknown", "backup_today", "telegram_checked", "sent_unknown"):
            self.assertIn(field, self.summary()["warnings"])
        self.status["checks"].append({"ok": False})
        self.assertEqual(self.summary()["exit_code"], 1)

    def test_owner_state_must_deny(self):
        self.data["owner"] = (200, {"private": PRIVATE})
        self.assertEqual(self.summary()["failures"], ["owner_http"])
        self.data["owner"] = (None, {})
        self.assertEqual(self.summary()["exit_code"], 2)
        self.health["owner_ready"] = False
        self.assertEqual(self.summary()["failures"], ["owner_ready"])

    def test_only_three_public_gets_and_no_redirects(self):
        health, status = (io.BytesIO(json.dumps(data).encode()) for data in (self.health, self.status))
        health.getcode = status.getcode = lambda: 200
        owner = urllib.error.HTTPError("", 403, "", {}, io.BytesIO())
        self.build.return_value.open.side_effect = [health, status, owner]
        with patch.object(Path, "read_text", return_value="https://example.test/\n"):
            self.assertEqual(pf.collect(None), self.data)
        handler = self.build.call_args.args[0]
        self.assertIsInstance(handler, pf.NoRedirect)
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, ""))
        urls = [c.args for c in self.build.return_value.open.call_args_list]
        self.assertEqual(urls, [("https://example.test" + path,) for path in
                                ("/api/health", "/api/public/status", "/api/owner/state")])

    def test_bad_host_and_network_errors(self):
        with patch.object(Path, "read_text", return_value="https://example.test/path?private"):
            self.assertIsNone(pf.collect(None)["health"][0])
        self.build.assert_not_called()
        opener = self.build.return_value
        opener.open.side_effect = TimeoutError(PRIVATE)
        self.assertEqual(pf.fetch(opener, "", "health"), (None, {}))
        self.assertEqual(pf.read_json(io.BytesIO(b"invalid")), {})
        self.assertEqual(pf.read_json(io.BytesIO(b"[]")), {})

    def test_never_read_owner_body(self):
        response = Mock(getcode=lambda: 200)
        self.build.return_value.open.return_value.__enter__.return_value = response
        self.assertEqual(pf.fetch(self.build.return_value, "", "owner"), (200, {}))
        response.read.assert_not_called()

    def test_offline_cli_redacts_both_formats(self):
        self.status.update(checks=[{"ok": False, "name": PRIVATE, "detail": PRIVATE}],
                           sent=[{"t": 110, "ok": 1, "fail": 0, "text": PRIVATE, "err": [PRIVATE]}],
                           commit=PRIVATE, version=PRIVATE)
        for extra in ([], ["--json"]):
            output = io.StringIO()
            files = [io.BytesIO(json.dumps(v).encode()) for v in (self.health, self.status)]
            with patch.object(Path, "open", side_effect=files), patch.object(Path, "read_text", return_value="403"), \
                    patch.object(pf, "local_version", return_value=VERSION), redirect_stdout(output):
                self.assertEqual(pf.main(["--offline", "snapshot"] + extra), 1)
            self.assertNotIn(PRIVATE, output.getvalue())
            if extra:
                report = json.loads(output.getvalue())
                self.assertTrue(report["offline"])
                self.assertIsNone(report["version"])
                self.assertEqual(report["http"]["owner"], 403)
        self.build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
