"""Общедоступный протокол. Сеть, рассылки и подключение Telegram не нужны."""
import gzip
import io
import json
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.client import HTTPResponse
from pathlib import Path
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import quote

import day_details as dd
import khl_live
import khl_replay
import league_reads
import lineup_khl

D = "2026-12-20"
NEXT = "2026-12-21"
ROW = [D, "22:40", "Хозяева", "Гости", "Дома", 39]
NOW = int(datetime.fromisoformat(NEXT + "T00:10:00+03:00").timestamp())


def sample(live=True, assist=None):
    return dict(home=ROW[2], away=ROW[3], live=live, score=[1, 0],
                goals=[dict(time="03:12", side=0, assists=[assist] if assist else [])],
                pens=[dict(time="20:01", side=1, min=2)], stats={"pim": [0, 2]})


class Details(unittest.TestCase):
    def setUp(self):
        # Доступны только календарь и отчёт, нет даже методов отправки.
        cal = {lg:[ROW.copy()] for lg in dd.ds.LEAGUES}
        self.api = SimpleNamespace(season=lambda: cal, LIVE={}, TL={}, _t_games={})
        self.read = Mock(side_effect=lambda *args: sample())
        self.service = dd.Details(self.read)

    def load(self, offset=0, lg="khl", date=NEXT, teams=None, wait=2):
        return self.service.public(self.api, lg, date, *(teams or ROW[2:4]), now=NOW+offset, wait=wait)

    # Игра уже есть в архиве. Проверяем минуту до старта с пустым табло и архивом,
    # сохраняя настоящий расчёт времени Уфы и обработчик получения протокола.
    @patch.object(dd.ds, "board", SimpleNamespace(rows={}))
    @patch.object(dd.matchdays, "PROTOCOLS", Mock(read_text=Mock(return_value='{"g":{}}')))
    def test_last_minute_is_upcoming_until_kickoff(self):
        # «Магнитка» — «Звезда», 23.12.2026. В 12:59 Уфы лига ещё готовила протокол.
        day = "2026-12-23"
        cal = {
            "vhl": [[day, "11:00", "Магнитка", "Звезда", "Магнитогорск", 512]],
            "khl": [[day, "15:30", "Сибирь", "Адмирал", "Новосибирск", 902383]],
            "mhl": [[day, "14:30", "Кузнецкие Медведи", "Спутник Ал", "Новокузнецк", 514]],
        }
        self.api.season = lambda: cal
        for lg, clock in (("vhl", "13:00"), ("khl", "17:30"), ("mhl", "16:30")):
            with self.subTest(league=lg):
                fixture = cal[lg][0]
                kickoff = int(datetime.fromisoformat(day + "T" + clock + ":00+05:00").timestamp())
                read = Mock(return_value=dict(home=fixture[2], away=fixture[3], live=True,
                                              score=[0, 0], goals=[], pens=[], stats={}))
                service = dd.Details(read)
                for seconds in (61, 60, 1):
                    reply = service.public(self.api, lg, day, *fixture[2:4], now=kickoff - seconds)
                    self.assertEqual(reply, dict(game=None, upcoming=True, pending=False, stale=False))
                read.assert_not_called()
                at_start = service.public(self.api, lg, day, *fixture[2:4], now=kickoff)
                self.assertEqual(at_start["game"]["score"], [0, 0])
                read.assert_called_once_with(lg, fixture, kickoff)

    def test_early_live_score_takes_priority_over_schedule(self):
        # 22:40 Москвы уже следующий день в Уфе. Табло обновилось на минуту раньше.
        start = int(datetime.fromisoformat(NEXT + "T00:40:00+05:00").timestamp())
        result = [[1, 0], "1", [], [], [], True]
        days = {NEXT: [[["00:40", *ROW[2:5], result]], [], []]}
        with patch.object(dd.matchdays, "public", return_value={"days": days}):
            reply = self.service.public(self.api, "khl", NEXT, *ROW[2:4], now=start - 60)
            self.assertEqual(reply["game"]["score"], [1, 0])
            self.read.assert_called_once()

    def test_only_fixture_in_ufa_day(self):
        self.assertIsNone(self.load(date=D))
        self.assertIsNone(self.load(teams=ROW[2:4][::-1]))
        self.assertIsNone(self.load(lg="other"))
        self.assertTrue(self.load(-7200)["upcoming"])
        self.read.assert_not_called()
        for lg in dd.ds.LEAGUES:
            g = self.load(lg=lg)["game"]
            self.assertEqual(g["date"], NEXT)
            self.assertEqual(g["goals"][0]["seconds"], 192)
            self.assertEqual(g["pens"][0]["period"], 2)
            self.assertEqual(self.read.call_args.args[1][0], D)
        self.assertEqual(self.read.call_count, 3)

    def test_shared_feed_corrections_and_full_replacement(self):
        self.load()
        self.load(5)
        self.assertEqual(self.read.call_count, 1)
        self.read.side_effect = [sample(assist="Поздняя передача"),
                                 dict(sample(), score=[0, 0]), sample(False), sample(True)]
        self.assertEqual(self.load(15)["game"]["goals"][0]["assists"], ["Поздняя передача"])
        revised = self.load(30)["game"]
        self.assertEqual(revised["goals"], [])
        self.assertTrue(revised["partial"])
        self.assertFalse(self.load(45)["game"]["live"])
        self.assertFalse(self.load(120)["game"]["live"])

    def test_failure_expires_live_data(self):
        self.load()
        self.read.side_effect = [None, OSError(), sample(False)]
        self.assertTrue(self.load(16)["stale"])
        self.assertIsNone(self.load(170)["game"])
        self.assertFalse(self.load(190)["stale"])

    def test_no_duplicate_requests_during_slow_refresh(self):
        block = threading.Event()
        self.read.side_effect = lambda *_: block.wait(3) and sample()
        try:
            self.assertTrue(self.load(wait=0)["pending"])
            self.assertTrue(self.load(wait=0)["pending"])
        finally:
            block.set()
        self.assertFalse(self.load()["pending"])
        self.read.assert_called_once()

    def test_shootout_and_mismatched_game(self):
        for live in (True, False):
            g = dict(sample(live), goals=[], stage="Б" if live else "", extra="" if live else "Б")
            checked = dd._verified(g, ROW, NEXT)
            self.assertFalse(checked.get("partial"))
            self.assertEqual(checked["goals"], [])
        self.assertIsNone(dd._verified(dict(sample(), home="Не тот клуб"), ROW, NEXT))

    def test_vhl_only_matching_id(self):
        key = dd.ds.key("vhl", ROW)
        with patch.object(dd.ds.board, "mapping", {"123456": [key, []]}), patch.object(dd.day_vhl, "load") as fetch:
            dd._read("vhl", ROW, NOW)
            fetch.assert_called_once_with(ROW, "123456", NOW, dd.ds.fetch)
            self.assertIsNone(dd._read("vhl", ROW[:5]+[42], NOW))


class CardHTTP(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, ZV_DATA=tmp, BOT_TOKEN="", ZV_OWNER_ID=""):
            import api
        self.api = api
        stack.enter_context(patch.object(api, "tg", side_effect=AssertionError("Telegram")))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть")))
        self.source = stack.enter_context(patch.object(dd.cards, "public"))
        stack.enter_context(patch.object(dd, "views", dd.CardViews()))
        game = dd._verified(sample(), ROW, NEXT)
        game.update(periods=[[1, 0], [0, 0]], periodStats=[{"sog": [1, 0]}, {"sog": [2, 1]}])
        self.card = dict(game=game, pending=False, stale=False, updated=NOW)
        self.source.return_value = self.card

    def get(self, league="khl", base=None, compact=True):
        path = "/api/public/matchdays/" + quote("/".join([league, NEXT, *ROW[2:4]]))
        request = "GET " + path + " HTTP/1.0\r\n"
        if compact:
            request += "X-Day-Delta: 1\r\n"
        if base:
            request += "If-None-Match: " + base + "\r\n"
        output = io.BytesIO()
        sock = Mock(makefile=Mock(return_value=io.BytesIO((request + "\r\n").encode())), sendall=output.write)
        self.api.H(sock, ("127.0.0.1", 1), Mock())
        output.seek(0)
        reply = HTTPResponse(Mock(makefile=Mock(return_value=output)))
        reply.begin()
        raw = reply.read()
        if reply.status == 304:
            self.assertEqual(raw, b"")
            self.assertNotIn("Content-Length", reply.headers)
        return reply.status, reply.headers.get("ETag"), json.loads(raw) if raw else None

    def test_full_legacy_and_fresh_unchanged(self):
        for lg in dd.ds.LEAGUES:
            status, tag, body = self.get(lg)
            self.assertEqual((status, body), (200, self.card))
            self.assertTrue(tag.startswith('W/"'))
            self.source.return_value = dict(self.card, updated=NOW+15, game=dict(self.card["game"]))
            self.assertEqual(self.get(lg, tag), (304, tag, None))
            self.assertEqual(self.get(lg, tag, compact=False), (200, None, self.source.return_value))
            self.assertEqual(self.get(lg, '"unknown"')[2], self.source.return_value)
            self.source.return_value = self.card
        self.assertEqual(self.source.call_count, 12, "Запрос всегда проверяет свежесть у Details.public")

    def test_corrections_without_score_change_and_cancelled_rows(self):
        for lg in dd.ds.LEAGUES:
            self.source.return_value = self.card
            _, base, old = self.get(lg)
            new = json.loads(json.dumps(old))
            game = new["game"]
            game["goals"][0]["assists"] = ["Передача"]
            game["stats"]["sog"] = [4, 1]
            game["periodStats"][1]["sog"] = [3, 1]
            game["pens"].append(dict(game["pens"][0], min=4))
            new["updated"] += 15
            self.source.return_value = new
            code, tag, patch1 = self.get(lg, base)
            self.assertEqual((code, patch1["base"]), (200, base))
            self.assertNotEqual(tag, base)
            self.assertNotIn("game", patch1)
            self.assertEqual(patch1["lists"], {"goals": [1, {"0": game["goals"][0]}],
                                               "periodStats": [2, {"1": game["periodStats"][1]}],
                                               "pens": [2, {"1": game["pens"][1]}]})
            self.assertEqual(patch1["stats"], {"sog": [4, 1]})
            self.assertEqual(self.get(lg, tag), (304, tag, None))
            self.source.return_value = dict(new, updated=NOW+30, game=dict(game, goals=[], score=[0, 0],
                                                  periods=[[0, 0], [0, 0]], pens=game["pens"][:1]))
            _, _, patch2 = self.get(lg, tag)
            self.assertEqual(patch2["fields"]["score"], [0, 0])
            self.assertEqual(patch2["lists"]["goals"], [0, {}])
            self.assertEqual(patch2["lists"]["pens"], [1, {}])
            self.assertEqual(self.get(lg, base)[2], self.source.return_value)

    def test_stale_pending_and_identity_never_use_wrong_base(self):
        _, base, _ = self.get()
        self.assertEqual(self.get("mhl", base)[2], self.card)
        for change in ({"pending": True}, {"stale": True}, {"game": None, "upcoming": True}):
            self.source.return_value = dict(self.card, **change)
            self.assertEqual(self.get(base=base), (200, None, self.source.return_value))
        self.source.return_value = dict(self.card, game=dict(self.card["game"], source="other-game"))
        self.assertEqual(self.get(base=base)[2], self.source.return_value)
        self.source.return_value = None
        self.assertEqual(self.get(base=base), (404, None, {}))

    def test_shared_change_and_bounded_eviction(self):
        key = ("khl", NEXT, *ROW[2:4])
        tag, _ = dd.views.encode(key, self.card, None)
        new = dict(self.card, updated=NOW+12, game=dict(self.card["game"], stage="2"))
        with ThreadPoolExecutor(max_workers=8) as pool:
            chunks = list(pool.map(lambda _: dd.views.encode(key, new, tag)[1], range(32)))
        self.assertEqual(json.loads(chunks[0])["fields"], {"stage": "2"})
        self.assertTrue(all(v is chunks[0] for v in chunks))
        for i in range(32):
            dd.views.encode((*key, i), self.card, None)
        self.assertEqual(len(dd.views.cache), 32)
        self.assertEqual(json.loads(dd.views.encode(key, new, tag)[1]), new)


class SharedReads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.dict(os.environ, ZV_DATA=tmp.name, BOT_TOKEN="", ZV_OWNER_ID=""):
            import api
        self.api = api
        for target in (patch.object(league_reads, "_reads", league_reads.OrderedDict()),
                       patch.object(dd.ds, "board", dd.ds.Board()),
                       patch.object(api, "_t_page", {}), patch.object(api, "_t_try", {}),
                       patch.object(api, "load", return_value={}), patch.object(api, "save"),
                       patch.object(dd.ds.urllib.request, "urlopen", side_effect=AssertionError("Сеть"))):
            target.start()
            self.addCleanup(target.stop)

    def test_sal_one_event_for_live_lite_and_replay(self):
        from test_khl_live import DAY, GAME, event
        row = [DAY, "17:30", "Ак Барс", "Салават Юлаев", "Казань", 902357]
        now = GAME["kickoff"] + 600
        doc = event(scores={"first_period": "1:0"})
        board = dd.ds.board
        board.due["calendar"] = now + 1
        board.tick({"khl": [row]}, now, lambda url: json.dumps([doc]))
        self.assertNotIn("score", board.recent("khl", DAY, now)[0])
        data = json.dumps(doc).encode()
        with patch.object(dd.ds.time, "time", return_value=now), patch.object(dd.ds, "_download", return_value=data) as get:
            self.assertEqual(lineup_khl._schedule(DAY, tuple(row[2:4]), GAME["kickoff"]), (1436, 902357, 3001587))
            self.assertEqual(khl_live.read(DAY, GAME)["h"], 1)
            game = dd._read("khl", row, now)
            self.assertEqual(game["goals"][0]["time"], "03:30")
            self.assertEqual(khl_replay._get("event_v2.json?id=3001587"), doc)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.args[1], 2.5)
            # Следующий опрос проверяет правку при прежнем счёте.
            doc["event"]["goals"][0]["author"]["name"] = "Иванов Иван"
            get.return_value = json.dumps(doc).encode()
            self.assertEqual(khl_live.read(DAY, GAME)["h"], 1)
            self.assertEqual(dd._read("khl", row, now)["goals"][0]["who"], "Иван Иванов")
            self.assertEqual(get.call_count, 2)
        self.assertFalse(board.recent("khl", DAY, now + dd.ds.FRESH))

    def test_changed_mobile_id_and_wrong_opponent(self):
        from test_khl_live import DAY, GAME, event
        row = [DAY, "17:30", "Ак Барс", "Салават Юлаев", "Казань", 902357]
        now = GAME["kickoff"] + 600
        old = event()["event"]
        changed = event(id=3001588)
        wrong = event(team_a=dict(id=41, name="Чужой клуб"))
        for current in (changed, event()):
            get = Mock(side_effect=[json.dumps(wrong), json.dumps([current]), json.dumps(current)])
            with patch.object(dd.day_mobile, "_DAYS", dd.day_mobile.OrderedDict()):
                result = dd.day_mobile._resolve("khl", row, now, get, [old])
            if current == changed:
                self.assertEqual(result[0]["id"], 3001588)
            else:
                self.assertIsNone(result)
            self.assertEqual(len({call.args[0] for call in get.call_args_list}), get.call_count)

    def test_farm_matching_protocol_only(self):
        from test_day_vhl import ROW as toros, NOW as now
        tolpar = ["2026-12-06", "", "Толпар", "МХК Динамо М", "Уфа", 437]
        board = dd.ds.board
        board.mapping = {"904444": [dd.ds.key("vhl", toros), []]}
        e = dict(id=3023000, khl_id=903455, outer_stage_id=1440,
                 start_at=int(datetime.fromisoformat("2026-12-06T17:00:00+03:00").timestamp())*1000,
                 team_a=dict(name=tolpar[2], id=10), team_b=dict(name=tolpar[3], id=20))
        board.fixtures["mhl", tolpar[0]] = now, (e,)
        cases = [("toros", toros, "vhl-online-904444"), ("tolpar", tolpar, "mhl-text-903455")]
        for club, row, stem in cases:
            raw = gzip.decompress((Path(__file__).parent / "fixtures" / (stem + ".html.gz")).read_bytes())
            with patch.object(self.api, "season", return_value={"vhl": [toros], "mhl": [tolpar]}), \
                    patch.object(dd.ds, "_download", return_value=raw) as get:
                feed = self.api.online_feed(club, row[0], now)
                self.assertEqual(feed["teams"], row[2:4])
                if club == "toros":
                    actual = dd._read("vhl", row, now)
                    self.assertEqual(actual, dd.day_vhl.load(row, "904444", now, lambda _: raw.decode()))
                    self.assertFalse(actual["partial"])
                else:
                    read = dd.day_mobile._mhl_report(e, row, dd.ds.fetch)
                    self.assertTrue(read() == raw.decode())
                    self.assertTrue(dd.ds.match_title(read().replace("06 дек", "6 дек"), row))
                    self.assertFalse(dd.ds.match_title(read(), row[:5] + [438]))
                    self.assertFalse(dd.ds.match_title(read(), row[:2] + row[2:4][::-1] + row[4:]))
                self.assertEqual(get.call_count, 1)
                self.assertTrue(get.call_args.args[0].endswith(stem[-6:] + ".html"))

    def test_late_lite_cannot_block_or_replace_live(self):
        started, release = threading.Event(), threading.Event()

        def slow():
            started.set()
            release.wait(3)
            return b"old"

        with ThreadPoolExecutor(2) as pool:
            old = pool.submit(league_reads.read, "A", slow)
            try:
                self.assertTrue(started.wait(1))
                live = pool.submit(league_reads.read, "A", lambda: b"new", urgent=True)
                self.assertEqual(live.result(timeout=1), b"new")
                self.assertEqual(league_reads.read("B", lambda: b"other"), b"other")
            finally:
                release.set()
            self.assertEqual(old.result(), b"old")
        self.assertEqual(league_reads.read("A", lambda: self.fail("Повтор")), b"new")

    def test_concurrent_read_and_failure(self):
        joined = threading.Event()
        def reader():
            self.assertTrue(joined.wait(2))
            return b"same"
        with ThreadPoolExecutor(2) as pool:
            ready = threading.Event()
            def start():
                ready.set()
                return reader()
            primary = pool.submit(league_reads.read, "A", start, urgent=True)
            self.assertTrue(ready.wait(1))
            future = league_reads._reads["A"][1]
            result = future.result
            def wait(timeout):
                joined.set()
                return result(timeout)
            with patch.object(future, "result", side_effect=wait):
                self.assertEqual(league_reads.read("A", lambda: self.fail("Второй запрос")), primary.result())
        with self.assertRaises(OSError):
            league_reads.read("A", Mock(side_effect=OSError()), urgent=True)
        self.assertEqual(league_reads.read("A", lambda: b"ok"), b"ok")

    def test_window_is_not_extended_and_storage_is_bounded(self):
        with patch.object(league_reads.time, "monotonic", return_value=1) as clock:
            for i in range(20):
                league_reads.read(str(i), lambda: b"last", urgent=True)
            self.assertLessEqual(len(league_reads._reads), 8)
            clock.return_value = 1 + league_reads.WINDOW - 0.001
            self.assertEqual(league_reads.read("19", lambda: None), b"last")
            clock.return_value += 0.001
            self.assertEqual(league_reads.read("19", lambda: b"fresh"), b"fresh")


if __name__ == "__main__":
    unittest.main()
