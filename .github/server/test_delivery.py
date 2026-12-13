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


class Federation(unittest.TestCase):
    day = "2026-12-13"
    ko = 1797165000
    page = """<title>Хоккей. Игра номер 3 13 дек 2026: РОССИЯ 25-КАЗАХСТАН (онлайн трансляция)</title>
    <h3 class="e-club_name">РОССИЯ 25</h3>
    <dt class="b-total_score"><h3>1&nbsp;&ndash;&nbsp;0</h3></dt>
    <dd class="b-period_score">2-й период</dd><h3 class="e-club_name">КАЗАХСТАН</h3>
    <li class="b-text_translation_item"><span class="e-event_time">27:11</span> Команда РОССИЯ 25 играет в полном составе</li>
    <li class="b-text_translation_item"><span class="e-event_time">25:11</span>
      Удаление. РОССИЯ 25. <b>7. Джиошвили Максим</b> 2 мин. Подножка</li>
    <li class="b-text_translation_item b-big_round_inside"><span class="e-event_time">11:45</span>
      <h3><b>1</b>—0</h3><span>БОЛ</span><p>Изменение счета: РОССИЯ 25. <b>70. Сурин Егор</b>
      ассистенты: 44. Шарипзянов Дамир, 97. Гусев Никита</p><p>В большинстве.</p></li>
    <li class="b-text_translation_item"><span class="e-event_time">09:46</span>
      Удаление. КАЗАХСТАН. <b>29. Алибек Абзал</b> 2 мин. Задержка соперника клюшкой</li>"""

    def test_details(self):
        league = '<div class="b-feed_matches_item m-now"><img alt="РОССИЯ 25"><img alt="КАЗАХСТАН"><a href="905770.html">'
        with patch.object(api, "fetch", side_effect=[league, self.page]), patch.object(api, "push_team") as send, \
                patch.object(api, "nat_calendar", return_value={self.day: dict(o="Казахстан", kickoff=self.ko)}), \
                patch.object(api, "team_match", side_effect=AssertionError("не нужен СЭ")), \
                patch.dict(api._cache, {"tids": {}, "sent": {}}), patch.dict(api.NATL, {}, clear=True), \
                patch.dict(api._t_try, {}, clear=True), patch.dict(api._t_page, {}, clear=True):
            api.team_tick("nat", self.ko + 3300)
            n = api.NATL
            g = n["goals"][0]
            self.assertEqual((g["t"], g["who"], g["a"], g["strength"]),
                             (705, "Егор Сурин", ["Дамир Шарипзянов", "Никита Гусев"], "БОЛ"))
            self.assertEqual([(p["who"], p["mine"], p["min"], p["why"]) for p in n["pens"]],
                             [("Абзал Алибек", False, 2, "задержка соперника клюшкой"),
                              ("Максим Джиошвили", True, 2, "подножка")])
            self.assertEqual(n["events"], [dict(t=1631, kind="full", mine=True)])
            self.assertEqual(n["fhr"], "905770")
            send.assert_not_called()

    def test_match_and_score(self):
        for day, opponent, page in [("2026-12-12", "Казахстан", self.page), (self.day, "Беларусь", self.page),
                                    (self.day, "Казахстан", self.page.replace("1&nbsp;", "2&nbsp;"))]:
            self.assertIsNone(api.fhr_parse(page, day, opponent, "905770"))

    def test_double_penalty(self):
        extra = self.page[self.page.rindex("<li"):].replace("2 мин. Задержка соперника клюшкой", "10 мин. Дисциплинарный штраф")
        parsed = api.fhr_parse(self.page + extra, self.day, "Казахстан", "905770")
        self.assertEqual([p["min"] for p in parsed["pens"]], [2, 10, 2])


if __name__ == "__main__":
    unittest.main()
