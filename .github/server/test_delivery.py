"""Проверки без сети, реального токена и рассылок."""
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

data = tempfile.TemporaryDirectory()
os.environ.update(ZV_DATA=data.name, BOT_TOKEN="test")
import api


def reply(value):
    return io.BytesIO(json.dumps(value).encode())


class Delivery(unittest.TestCase):
    def send(self, *answers):
        with patch.object(api.urllib.request, "urlopen", side_effect=answers) as request, \
                patch.object(api.time, "sleep") as sleep, patch.object(api, "send_slot"):
            result = api.tg("sendMessage", chat_id=1, text="тест")
            self.assertEqual(request.call_count, len(answers))
            return result, sleep

    def test_limit(self):
        def limit():
            body = reply({"ok": False, "error_code": 429, "parameters": {"retry_after": 2}})
            return urllib.error.HTTPError("https://example.org", 429, "", {}, body)
        result, sleep = self.send(limit(), reply({"ok": True}))
        sleep.assert_called_once_with(2)
        self.assertTrue(result["ok"])
        self.assertFalse(self.send(limit(), limit())[0]["ok"])

    def test_no_duplicates(self):
        self.assertIn("TimeoutError", self.send(TimeoutError())[0]["description"])
        self.assertFalse(self.send(reply({"ok": False, "error_code": 403}))[0]["ok"])
        self.assertTrue(self.send(ConnectionRefusedError(), reply({"ok": True}))[0]["ok"])


class Scoreboard(unittest.TestCase):
    def test_feed(self):
        d, ko = "2026-12-13", 1797165000
        rec = {"id": "133078", "home": True, "o": "Казахстан", "kickoff": ko}
        board = """<a href="/hockey/L/matchcenter/133078/" class="status-not-started">
          <div class="se-matchcenter-matches__match-status">1-й перерыв</div>
          <div class="se-matchcenter-matches__match-score">1 : 0&nbsp;</div></a>"""
        self.assertIsNone(api.nat_scoreboard(board, "13307"))
        self.assertIsNone(api.nat_scoreboard(board.replace("1-й перерыв", "не начался"), rec["id"]))
        with patch.object(api, "nat_calendar", return_value={d: rec}), patch.object(api, "team_match", return_value=rec), \
                patch.object(api, "fetch", return_value=""), patch.object(api, "page_cached", return_value=board) as day, \
                patch.object(api, "push_team") as send:
            api.team_tick("nat", ko + 3300)
            self.assertEqual((api.NATL["us"], api.NATL["them"], api.NATL["period"]), (1, 0, 1))
            self.assertTrue(api.NATL["intermission"] and api.NATL["score_only"])
            send.assert_not_called()
            day.return_value = ""
            api.team_tick("nat", ko + 3320)
            self.assertTrue(api.NATL["wait"])
            self.assertEqual(api.NATL["us"], 1)
            day.return_value = board.replace("1 : 0", "2 : 0").replace("1-й перерыв", "2-й период")
            api.team_tick("nat", ko + 3340)
            api.team_tick("nat", ko + 3360)
            send.assert_called_once()
            day.return_value = board
            api.team_tick("nat", ko + 3370)
            self.assertEqual((api.NATL["period"], api.NATL["us"]), (2, 2))
            send.assert_called_once()
            goals = [dict(t=i*100, p=1, h=i, a=0, home=True, who="", ast=[]) for i in (1, 2)]
            full = dict(code="2st-period", period=2, h=2, a=0, goals=goals, pens=[], x="", ko=ko)
            with patch.object(api, "se_feed", return_value=full):
                api.team_tick("nat", ko + 3380)
                self.assertEqual(len(api.NATL["goals"]), 2)
                send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
