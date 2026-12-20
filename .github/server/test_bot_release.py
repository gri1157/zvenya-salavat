"""Автономная проверка выпуска. Только временные данные, подменённый Telegram и дочерние процессы."""
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, ZV_DATA=folder, BOT_TOKEN=""):
    import api
    import bot_release


HERE = Path(__file__).resolve().parent


class Release(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.page = self.root / "index.html"
        self.page.write_text('const APP_VERSION="1.0.1";')
        (self.root / "api.py").write_text('RUN_VERSION="1.0.1"')
        self.helper = self.root / "lineup.py"
        self.helper.write_text("ok=True")
        self.w = api.RELEASE
        stack.enter_context(patch.multiple(self.w, root=self.root, running=bot_release.stamp(self.root),
                                           status={"state": "current"}, pending=None))
        stack.enter_context(patch.multiple(api, PAGE=str(self.page), RUN_VERSION="1.0.1", LIVE={}, TL={},
                                           DATA=str(self.root), _cache={}, BOT_SETUP={}, BOTLOG=[]))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть")))
        self.exit = stack.enter_context(patch.object(os, "_exit", side_effect=SystemExit))
        self.tg = stack.enter_context(patch.object(api, "tg", side_effect=AssertionError("Отправка")))
        self.now = 1800000000

    def check(self, state):
        self.now += 5
        self.assertEqual(self.w.poll(api, self.now), state)
        self.assertEqual(self.w.status["state"], state)
        if state == "invalid":
            self.assertTrue(self.w.problem(self.now))
        self.exit.assert_not_called()

    def restart(self):
        with self.assertRaises(SystemExit):
            self.w.poll(api, self.now + 5)
        self.exit.assert_called_once_with(0)
        self.tg.assert_not_called()

    def test_data_and_reverted_update(self):
        self.page.write_text('const APP_VERSION="1.0.1"; const UPDATED={"n":8};')
        (self.root / "test_only.py").write_text("invalid test")
        self.helper.touch()
        self.check("current")
        self.page.write_text('const APP_VERSION="1.0.2";')
        self.check("checking")
        self.page.write_text('const APP_VERSION="1.0.1";')
        self.check("current")
        self.page.write_text("недописанная страница", encoding="utf8")
        self.check("invalid")
        self.page.write_text('const APP_VERSION="1.0.1";')
        self.check("current")

    def test_version_after_large_stylesheet(self):
        self.page.write_text(" " * 250000 + '\nconst APP_VERSION="1.0.2";')
        self.assertEqual(api.page_version(), "1.0.2")
        self.check("checking")
        self.restart()

    def test_page_only_and_new_candidate_during_match(self):
        self.page.write_text('const APP_VERSION="1.0.2";')
        self.check("checking")
        api.LIVE.update(on=True, period=4, fin=False)
        self.check("match")
        api.LIVE["fin"] = True
        for team in ("toros", "tolpar", "nat"):
            api.TL[team] = dict(on=True, period=2, fin=False)
            self.check("match")
            api.TL[team]["fin"] = True
        self.page.write_text('const APP_VERSION="1.0.3";')
        self.check("checking")
        self.assertEqual(api.RUN_VERSION, "1.0.1")
        self.restart()

    def test_server_module_only_and_failed_import(self):
        self.helper.write_text("ok = {")
        self.check("checking")
        self.check("invalid")
        self.helper.write_text("ok=False")
        (self.root / "api.py").write_text("import missing_module_for_test")
        self.check("checking")
        self.check("invalid")
        (self.root / "api.py").write_text('RUN_VERSION="1.0.1"')
        self.check("checking")
        self.restart()

    def test_change_during_preflight(self):
        self.helper.write_text("ok=False")
        self.check("checking")
        with patch.object(bot_release, "preflight", side_effect=lambda *_: self.helper.write_text("ok=True")):
            self.check("checking")
        self.check("current")

    def test_monitor_and_active_replay(self):
        self.page.write_text('const APP_VERSION="1.0.2";')
        self.check("checking")
        with api.goal_auto._guard:
            self.check("busy")
        self.assertEqual(self.w.problem(self.now), "")
        self.assertTrue(self.w.problem(self.now + 301))
        self.w.mark("busy", self.now + 602)
        self.assertTrue(self.w.problem(self.now + 602))
        self.w.mark("match", self.now + 700)
        self.w.mark("match", self.now + 3600)
        self.assertEqual(self.w.problem(self.now + 3601), "")
        self.restart()

    def test_busy_job_finishes_even_on_error(self):
        @self.w.work
        def job():
            raise OSError("прервано")
        with self.assertRaises(OSError):
            job()
        self.assertEqual(self.w.active, 0)

    def test_defers_until_receipts_saved(self):
        self.page.write_text('const APP_VERSION="1.0.2";')
        self.check("checking")
        api.load("subs")["11"] = {"on": True}
        def send(*args, **kwargs):
            self.check("busy")
            return {"ok": True, "result": {"message_id": 2}}
        with patch.object(api, "tg", side_effect=send) as stub:
            api.push("Проверка", kind="start", groups=False, delivery_key="start")
            stub.assert_called_once()
        self.assertTrue(api.load("delivery_runs")["start"]["done"])
        self.assertEqual(self.w.active, 0)
        self.restart()

    def test_telegram_readback_without_messages(self):
        state = {}
        def mock(method, **params):
            if method == "setWebhook":
                self.assertFalse(params.get("drop_pending_updates"))
                state["getWebhookInfo"] = {"url": params["url"]}
            if method == "setMyCommands":
                state["getMyCommands"] = params["commands"]
            if method == "setChatMenuButton":
                state["getChatMenuButton"] = params["menu_button"]
            return {"ok": True, "result": state.get(method, True)}
        with patch.multiple(api, TOKEN="offline", APP="https://example.test"), patch.object(api, "tg", side_effect=mock) as t:
            api.bot_setup()
            self.assertTrue(all(api.BOT_SETUP[k] for k in ("webhook", "commands", "menu")))
            self.assertEqual(len(state["getMyCommands"]), 6)
            self.assertFalse(any(x.args[0].startswith("send") for x in t.call_args_list))
            with patch.object(api, "tg", side_effect=lambda m, **kw: {"ok": True, "result": []}
                              if m in ("getMyCommands", "getChatMenuButton") else mock(m, **kw)):
                api.bot_setup()
                self.assertFalse(api.BOT_SETUP["commands"])
                self.assertFalse(api.BOT_SETUP["menu"])

    def test_real_restart_with_same_journals(self):
        # Закрываем настоящий процесс-наблюдатель. Второй читает с диска те же квитанции.
        setup = '''
import api, pathlib, sys
def fake(method, **kw):
    sent.append(kw.get("chat_id"))
    return {"ok":True, "result":{"message_id":len(sent)}}
sent=[]
api.tg=fake
def broadcast():
    api.push("Матч",kind="start",delivery_key="sal|game|start")
'''
        def child(text):
            return subprocess.run([sys.executable, "-B", "-c", setup + text], cwd=str(HERE), timeout=15,
                                  env={"ZV_DATA":str(self.root), "ZV_PAGE":str(self.page), "BOT_TOKEN":""}, check=True)
        child('''
api.load("subs")["123"]={"on":True}
api.load("groups")["-123"]={"on":True}
api.save("subs")
api.save("groups")
broadcast()
assert sorted(sent)==[-123,123], sent
assert api.RUN_VERSION=="1.0.1"
pathlib.Path(api.PAGE).write_text('const APP_VERSION="1.0.2";')
api.watch_self(0.01)
raise RuntimeError("Нет выхода")
''')
        child('''
assert api.RUN_VERSION==api.page_version()=="1.0.2"
assert api.RELEASE.poll(api,1)=="current"
assert api.load("subs")["123"]["on"] and api.load("groups")["-123"]["on"]
broadcast()
assert not sent, sent
''')
        bot_release.preflight(HERE, self.page, "1.0.2")


if __name__ == "__main__":
    unittest.main()
