"""Импорт MP4. Никаких сетевых запросов и реальных уведомлений."""
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from test_goal_media import api, MP4, OWNER, request
import goal_auto as auto
import goal_media as store
import goal_channels


DAY = "2026-12-16"
START = api.ko_at(DAY, "19:30")
TARGET = ("sal", DAY, 0, 1)
CLIP = dict(us=0, them=1, t=210, who="Галимов", post=17, channel="hc_akbars",
            url="https://cdn4.telesco.pe/file/clip.mp4?token=" + "x"*25)


class ImportTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.now = START
        self.calls = []
        self.goal = dict(us=0, them=1, who=CLIP["who"], t=210, mine=False, at=START + 300)
        self.live = dict(on=True, d=DAY, kickoff=START, o="Ак Барс", home=False, us=0, them=1, goals=[self.goal])
        self.storage = {"subs": {str(OWNER): {"on": True}}, "groups": {"-1": {"on": True}}}
        for p in (patch.dict(os.environ, ZV_OWNER_ID=str(OWNER)),
                  patch.object(api, "DATA", work.name), patch.object(api, "APP", "https://app.invalid"),
                  patch.object(api, "_cache", self.storage), patch.object(api, "LIVE", self.live),
                  patch.object(api, "bot_name", return_value="test_bot"),
                  patch.object(api, "tg", side_effect=self.tg),
                  patch.object(api.time, "time", side_effect=lambda: self.now), patch.object(api.time, "sleep"),
                  patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("network")),
                  patch.object(auto, "_due", {}), patch.object(store, "_pending", {}),
                  patch.object(store._telegram, "open", side_effect=self.mp4),
                  patch.object(goal_channels, "find", return_value=[CLIP])):
            p.start()
            self.addCleanup(p.stop)

    def tg(self, method, **params):
        self.calls.append((method, params))
        return {"ok": True, "result": {"message_id": len(self.calls), "video": {"file_id": "cached"}}}

    def mp4(self, url, timeout):
        self.assertEqual(url, CLIP["url"])
        f = io.BytesIO(MP4)
        f.headers, f.status = {"Content-Type": "video/mp4", "Content-Length": str(len(MP4))}, 200
        return f

    def opt(self, verb="on", code="hc_akbars", owner=OWNER, kind="private"):
        q = {"id": "test", "from": {"id": owner}, "message": {"chat": {"id": owner, "type": kind}},
             "data": f"clips|{verb}|{code}"}
        return api.bot_update(dict(callback_query=q))

    def setup_goal(self):
        self.opt()
        self.now += 300
        api.push("Гол", kind="goal", goal=TARGET[1:], **api.chat_mk(DAY))
        self.calls.clear()
        self.now += 60

    def test_private(self):
        menu = api.bot_update({"message": {"chat": {"type": "private", "id": OWNER},
                                           "from": {"id": OWNER}, "text": "/goal"}})
        self.assertEqual(len(menu["reply_markup"]["inline_keyboard"]), 2)
        for args in ({"owner": 13}, {"kind": "group"}, {"code": "other"}):
            self.assertIn("только владельцу", self.opt(**args)["text"])
        self.now += 360
        auto.collect(api, self.now)
        self.opt()  # заднее число исключено
        auto.collect(api, self.now)
        self.opt("off")
        self.assertFalse(auto._enabled(api))
        goal_channels.find.assert_not_called()
        self.assertFalse(self.calls)

    def test_inline(self):
        self.setup_goal()
        auto.collect(api, self.now)
        goal_channels.find.assert_called_once_with(self.live, {"hc_akbars"})
        self.assertEqual([m for m, _ in self.calls], ["editMessageMedia"] * 2)
        item = store.public(api, *TARGET)
        path = "/api/public/goal/" + item["id"] + ".mp4"
        self.assertEqual(self.calls[0][1]["media"]["media"], api.APP + path)
        self.assertEqual(self.calls[1][1]["media"]["media"], "cached")
        self.assertEqual(request(path)[2], MP4)
        self.assertEqual(request(path, "bytes=3-10")[2], MP4[3:11])
        self.assertNotIn("telesco", str(self.storage))
        for k in ("goal_notices", "goal_sources", store.STORE):
            api._cache.pop(k)
        auto._due.clear()
        auto.collect(api, self.now + 90)
        self.assertEqual(len(self.calls), 2)
        store._telegram.open.assert_called_once()
        self.assertEqual(api.replay_attached(*TARGET), 0)
        api._cancel_goal(*TARGET)
        self.assertEqual(request(path)[0], 404)
        auto.collect(api, self.now + 120)
        store._telegram.open.assert_called_once()

    def test_revocation(self):
        self.setup_goal()
        def revoke(url, timeout):
            self.opt("off")
            return self.mp4(url, timeout)
        store._telegram.open.side_effect = revoke
        auto.collect(api, self.now)
        store._telegram.open.assert_called_once()
        self.assertFalse(store.public(api, *TARGET))
        self.assertFalse(self.calls)

    def test_skip(self):
        self.setup_goal()
        for change in (dict(on=False), dict(kept=True), dict(cancelled=True), dict(o="Другие"),
                       dict(kickoff=START - 86400), dict(d="2026-12-17")):
            with patch.dict(self.live, change):
                auto.collect(api, self.now)
        auto.collect(api, self.now + 2000)
        goal_channels.find.assert_not_called()
        for change in (dict(url="https://example.invalid/bad.mp4"), dict(who="Другой"), dict(channel="hcsu61")):
            goal_channels.find.return_value = [dict(CLIP, **change)]
            auto.collect(api, self.now)
        store._telegram.open.assert_not_called()
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
