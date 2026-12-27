"""Повторы КХЛ для голов обеих команд. Подменяем календарь и ответ КХЛ, сеть отключена."""
import json
import os
import tempfile
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import khl_replay as khl
from test_goal_media import api, request


DAY = "2026-12-06"
URL = "/api/public/khl-replays/"


def goal(when, score, name, club, quote):
    path = "//api-video.khl.ru/iframe/feed/start/free_test/q%d/fixture/123456" % quote
    return dict(time=when, period=1 if when < 1200 else 3, score=score,
                author=dict(team_id=club, name=name),
                quote=dict(free=True, match_id="902348", id=quote,
                           iframe_code='<iframe src="%s?width=100%%25&height=100%%25"></iframe>' % path,
                           iframe_url=path + "?width=640&height=397", feed_url="PRIVATE"))


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / ".github" / "data"
        path.mkdir(parents=True)
        self.file = path / "league-games.json"
        self.live = {}
        self.match = dict(id=3001551, khl_id=902348, start_at=1796556600000,
                          team_a=dict(name=khl.SAL, khl_id=38, id=32),
                          team_b=dict(name="Северсталь", khl_id=56, id=42))
        self.goals = [goal(2410, "1:1", "Подшивалов Иван", 42, 2924800),
                      goal(89, "1:0", "Цулыгин Ярослав", 32, 2923860)]
        self.archive = dict(id=902348, d=DAY, h=khl.SAL, a="Северсталь",
                            gl=[[89, 0, "Цулыгин"], [2410, 1, "Подшивалов"]])
        self.store()
        self.event = dict(self.match, goals=self.goals)
        self.calls = []
        for mock in [patch.object(api, "PAGE", str(Path(tmp.name) / "index.html")),
                     patch.object(api, "LIVE", self.live), patch.object(khl, "_cache", {}),
                     patch.object(khl, "_get", side_effect=self.fetch),
                     patch.object(khl.urllib.request, "urlopen", side_effect=AssertionError("Запрос в сеть"))]:
            mock.start()
            self.addCleanup(mock.stop)

    def store(self):
        self.file.write_text(json.dumps({"g": {"902348": self.archive}}))

    def fetch(self, path):
        self.calls.append(path)
        if path.startswith("events_v2.json?"):
            return [{"event": self.match}]
        self.assertEqual(path, "event_v2.json?id=%d" % self.match["id"])
        return {"event": self.event}

    def get(self, day=DAY):
        code, headers, body = request(URL + day)
        self.assertEqual(code, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(b"PRIVATE", body)
        return json.loads(body)["items"]

    def test_home_own_and_equalizer(self):
        self.goals[0]["quote"].update(start_ts=10000, finish_ts=75000)
        self.goals[0]["author"]["shirt_number"] = 77
        rows = self.get()
        self.assertEqual(rows[1]["edit"], [10000, 75000])
        self.assertEqual(rows[1]["number"], 77)
        self.assertNotIn("edit", rows[0])
        self.assertNotIn("number", rows[0])
        self.assertEqual([r["mine"] for r in rows], [True, False])
        opponent = rows[1]
        self.assertEqual((opponent["quote"], opponent["us"], opponent["them"], opponent["t"]),
                         (2924800, 1, 1, 2410))
        self.assertEqual(opponent["who"], "Подшивалов Иван")
        self.assertTrue(opponent["src"].startswith("https://api-video.khl.ru/iframe/feed/start/"))
        self.assertIn("width=100%25", opponent["src"])
        self.assertEqual(rows, self.get())
        self.assertEqual(len(self.calls), 2)

    def test_motion_scoped_to_exact_edit_and_pro_request(self):
        self.goals[0]["quote"].update(start_ts=10000, finish_ts=75000)
        self.goals[0]["author"]["shirt_number"] = 77
        clip = dict(quote=2924800, start=10000, end=75000, at=11.1,
                    motion=dict(v=1, people=[[1, 77]], count=22, dots=6, data="AAAA"))
        self.archive["ice"] = [None, dict(score="1:1", clock=2410, mine=False, number=77, clip=clip)]
        self.store()
        self.assertNotIn("motion", self.get()[1])
        pro = self.get(DAY+"?motion=1")
        self.assertNotIn("motion", pro[0])
        self.assertEqual(pro[1]["motion"], clip["motion"])
        self.assertNotIn("motion", self.get()[1])
        self.assertEqual(len(self.calls), 2)
        clip["end"] -= 1
        self.store()
        self.assertNotIn("motion", self.get(DAY+"?motion=1")[1])

    def test_away_uses_club_first(self):
        self.archive.update(h="Северсталь", a=khl.SAL, gl=[[89, 0, "Подшивалов"]])
        self.store()
        self.match["team_a"], self.match["team_b"] = self.match["team_b"], self.match["team_a"]
        self.event = dict(self.match, goals=[goal(89, "1:0", "Подшивалов Иван", 42, 2924800)])
        r, = self.get()
        self.assertEqual((r["us"], r["them"], r["mine"]), (0, 1, False))

    def test_derby_away_all_goals_and_corrected_clock(self):
        data = json.loads((Path(__file__).parent / "fixtures/derby_1612.json").read_text())
        self.match = data["event"]
        day = "2026-12-16"
        final = next(v["goals"] for v in reversed(data["changes"].values()) if "goals" in v)
        # Реальные номера эпизодов матча, временные адреса плеера подменены.
        quotes = [2955148, 2955252, 2955292, 2955808, 2956116, 2956192, 2956472, 2956500,
                  2956648, 2956684, 2956732]
        self.event = dict(self.match, goals=[])
        self.live.update(on=True, d=day, o="Ак Барс", home=False, us=5, them=6, goals=[])
        for i, q in zip(reversed(final), quotes):
            g = data["goals"][i]
            them, us = map(int, g["score"].split(":"))
            who = next(row[1] for row in reversed(data["se_goals"])
                       if row[0] == g["time"] and row[2:] == [them, us])
            video = goal(g["time"], "", "", 0, q)["quote"]
            video["match_id"] = str(self.match["khl_id"])
            self.event["goals"].append(dict(g, quote=video))
            self.live["goals"].append(dict(us=us, them=them, t=g["time"], who=who,
                                           mine=g["author"]["team_id"] == self.match["team_b"]["id"]))
        with patch.dict(self.live["goals"][6], t=2408):
            self.assertEqual([r["quote"] for r in self.get(day)], quotes[:6] + quotes[7:])
        rows = self.get(day)
        self.assertEqual([r["quote"] for r in rows], quotes)
        self.assertEqual(sum(r["mine"] for r in rows), 5)
        self.assertEqual(self.live["goals"][-1]["who"], "Мэттью Маджо")
        self.assertEqual(rows[-1]["who"], "Маджио Мэттью")
        self.assertFalse(khl._author("Маджио Мэттью", "Маджоров Мэттью"))

    def test_new_goal_while_offline_keeps_verified_replays_until_expiry(self):
        with patch.object(khl.time, "monotonic", return_value=1):
            original = self.get()
        stamp = self.file.stat().st_mtime_ns
        self.archive["gl"].append([2700, 0, "Сучков"])
        self.store()
        # Записи могли попасть на одну отметку часов файловой системы.
        os.utime(self.file, ns=(stamp, stamp))
        with patch.object(khl, "_get", side_effect=TimeoutError):
            for now in (2, 35, 178, 182):
                with patch.object(khl.time, "monotonic", return_value=now):
                    self.assertEqual(self.get(), original if now < 181 else [])
        self.goals.append(goal(2700, "2:1", "Сучков Егор", 32, 2924902))
        # Остаёмся на той же шкале времени, не зависим от uptime машины.
        with patch.object(khl.time, "monotonic", return_value=191):
            self.assertEqual(len(self.get()), 3)

    def test_same_size_same_timestamp_still_rechecks_author(self):
        first = self.get()
        self.assertEqual(len(first), 2)
        before = self.file.stat()
        self.archive["gl"][0][2] = "А" * len(self.archive["gl"][0][2])
        self.store()
        os.utime(self.file, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(before.st_size, self.file.stat().st_size)
        self.assertEqual(self.get(), first[1:])

    def test_review_and_revoked_video_invalidate_only_affected_goal(self):
        original = self.get()
        self.live.update(d=DAY, on=True, home=True, o="Северсталь", us=1, them=1, score_only=True,
                         goals=[dict(us=r["us"], them=r["them"], t=r["t"], who=r["who"], mine=r["mine"])
                                for r in original])
        with patch.object(khl, "_get", side_effect=TimeoutError):
            self.assertEqual(self.get(), original)
            self.live.update(them=0)
            self.assertEqual(self.get(), original[:1])
            self.live.update(them=1)
            self.live["goals"][1]["who"] = "Другой Иван"
            self.assertEqual(self.get(), original[:1])
        self.live["goals"][1]["who"] = "Подшивалов Иван"
        self.assertEqual(self.get(), original)
        self.goals[0]["quote"]["free"] = False
        with patch.object(khl.time, "monotonic", return_value=khl.time.monotonic() + 30):
            self.assertEqual(self.get(), original[:1])
        self.live.update(cancelled=True)
        self.assertEqual(self.get(), [])

    def test_cancellation_during_fetch_prevents_publication_of_stale_goal(self):
        original = self.get()
        khl._cache.clear()
        def cancel(*_):
            self.archive["gl"].pop()
            self.store()
            return original
        with patch.object(khl, "_fetch", side_effect=cancel):
            self.assertEqual(self.get(), original[:1])

    def test_skip_unverified_goals(self):
        for key, value in [("score", "0:1"), ("time", 2411), ("period", 5), ("author", dict(team_id=32, name="Подшивалов Иван")),
                           ("author", dict(team_id=42, name="Другой Иван")), ("quote", None)]:
            with self.subTest(key=key), patch.dict(self.goals[0], {key: value}):
                khl._cache.clear()
                self.assertEqual([r["quote"] for r in self.get()], [2923860])

    def test_reject_changed_game_and_unknown_dates(self):
        for day in ["2026-02-30", "2026-12-07", "other"]:
            self.assertEqual(self.get(day), [])
        self.assertFalse(self.calls)
        for key, value in [("id", 1234), ("khl_id", 12345), ("start_at", 0), ("team_b", {"name": "СКА"})]:
            with self.subTest(key=key), patch.dict(self.event, {key: value}):
                khl._cache.clear()
                self.assertEqual(self.get(), [])

    def test_only_official_free_embeds(self):
        q = self.goals[0]["quote"]
        for change in [dict(free=False), dict(match_id="1"), dict(id=1), dict(iframe_url=""),
                       dict(iframe_code=q["iframe_code"].replace(".ru/", ".ru.invalid/")),
                       dict(iframe_code=q["iframe_code"].replace("q2924800", "q2924801"))]:
            self.assertIsNone(khl._embed(dict(q, **change), 902348))

    def test_live_without_archive_and_cancellation(self):
        self.file.unlink()
        self.live.update(d=DAY, on=True, home=True, o="Северсталь", us=1, them=1, goals=[
            dict(us=1, them=1, t=2410, who="Иван Подшивалов", mine=False)])
        self.assertEqual([r["quote"] for r in self.get()], [2924800])
        self.live.update(them=0, goals=[])
        self.assertEqual(self.get(), [])
        self.live.update(us=1, them=1, score_only=True)
        self.assertEqual(self.get(), [])

    def test_parallel_requests_share_one_fetch(self):
        start = threading.Event()
        resume = threading.Event()
        def one(day, source):
            start.set()
            self.assertTrue(resume.wait(3))
            return [{"quote": 1}]
        with patch.object(khl, "_fetch", side_effect=one) as mock, ThreadPoolExecutor(2) as pool:
            a = pool.submit(self.get)
            self.assertTrue(start.wait(3))
            b = pool.submit(self.get)
            resume.set()
            self.assertEqual(a.result(), [{"quote": 1}])
            self.assertEqual(b.result(), a.result())
            mock.assert_called_once()
        self.assertFalse(khl._loading)

    def test_archive_marks_opponent_and_assists_from_protocol(self):
        self.live.update(d=DAY, home=False, o="Северсталь",
                         goals=[dict(us=1, them=1, t=2410, who="Подшивалов", mine=False, a=["Веряев"])])
        archive = [dict(d=DAY, us=1, them=1), dict(d=DAY, us=2, them=2)]
        with patch.object(api.goal_media, "recent", return_value=archive), patch.object(api, "calendar", return_value={}):
            matched, unknown = api.recent_sal_replays()
        self.assertIs(matched["mine"], False)
        self.assertIs(matched["home"], False)
        self.assertEqual(matched["a"], ["Веряев"])
        self.assertNotIn("mine", unknown)

    def test_changed_during_fetch_and_outage(self):
        def cancel(*a):
            self.file.unlink()
            return [{"quote": 1}]
        with patch.object(khl, "_fetch", side_effect=cancel):
            self.assertEqual(self.get(), [])
        self.store()
        khl._cache.clear()
        with patch.object(khl, "_get", side_effect=TimeoutError):
            self.assertEqual(self.get(), [])
        self.assertFalse(khl._loading)


if __name__ == "__main__":
    unittest.main()
