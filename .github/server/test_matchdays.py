"""Матчи дня. Изолированный календарь, сторонних запросов нет."""
import unittest
import tempfile
import json
import io
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

import day_scores as ds

import matchdays as md

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, ZV_DATA=folder, BOT_TOKEN=""):
    import api

D = "2026-12-19"
SAL = "Салават Юлаев"
ROW = [D, "14:30", SAL, "Адмирал", "Уфа", 123]
GAME = dict(d=D, h=SAL, a="Адмирал", s=[2, 1], x="ОТ",
            per=[[1, 0], [0, 0], [0, 1], [1, 0]], sh=[34, 22],
            gl=[[755, 0, "Шипачёв", ["Жаровский", "Алалыкин"], "БОЛ"],
                [3448, 1, "Шулак", ["Муранов"], "БОЛ"], [3780, 0, "Цулыгин", ["Алалыкин"], "РАВ"]])


class MatchDays(unittest.TestCase):
    def test_omsk_preparation_keeps_ufa_start(self):
        day = "2026-12-29"
        row = [day, "14:00", "Омские Крылья", "Зауралье", "Омск", 548]
        feed = {ds.key("vhl", row): ["", [0, 0], "1", [], 101]}
        for tab in ({}, feed):
            game = md.build({"vhl": [row]}, {}, [[], [], []], tab, now=101)[day][1]
            self.assertEqual(len(game), 1)
            self.assertEqual(game[0][:3], ["16:00", *row[2:4]])

    def test_ufa_sort_leagues_rollover(self):
        cal = {"khl": [ROW, [D, "8:00", "А", "Б", "", 10], [D, "23:10", "Г", "Д", "", 123]],
               "vhl": [[D, "", "Торос", "Молот", "", 123]], "mhl": [[D, "?", "А", "Б", "", 123], []]}
        days = md.build(cal, {"123": GAME}, [[], [], []])
        self.assertEqual(list(map(len, days[D])), [2, 1, 1])
        self.assertEqual([row[0] for row in days[D][0]], ["10:00", "16:30"])
        self.assertEqual(days["2026-12-20"][0][0][0], "01:10")
        self.assertIsNone(days["2026-12-20"][0][0][4])
        self.assertEqual(days[D][1][0], ["", "Торос", "Молот", "", None])
        self.assertEqual(days[D][2][0][0], "")

    def test_score_only_matching_protocol_and_complete_authors(self):
        def score(game):
            return md.build({"khl": [ROW]}, {"123": game}, [[dict(d=D, home=True, o="Адмирал", us=1, them=1,
                                                                      on=True, period=3)], [], []])[D][0][0][4]
        self.assertEqual(score(GAME), [[2, 1], "ОТ", GAME["per"], [34, 22], GAME["gl"], False])
        self.assertFalse(score(dict(GAME, gl=GAME["gl"][1:]))[4])
        for change in ({"d": "2026-12-17"}, {"a": "Динамо"}, {"s": [0, 0]}):
            self.assertIsNone(md.result(dict(GAME, **change), D, SAL, "Адмирал"))
        self.assertTrue(md.result(dict(GAME, a="Динамо Минск"), D, SAL, "Динамо Мн"))

    def test_standby_live_and_result_away(self):
        raw = [D, "", "Молот", "Торос", "", 9]
        data = dict(d=D, home=False, o="Молот", us=2, them=1, per={"now":{"sog":[22, 34]}, "ps":[{"sc":[2, 1]}]})
        def match(*changes):
            return md.build({"vhl":[raw]}, {}, [[], [dict(data, **c) for c in changes], []])[D][1][0][4]
        self.assertIsNone(match({"on":False, "us":0, "them":0}))
        self.assertIsNone(match({"on":True, "period":0}))
        self.assertIsNone(match({"fin":True, "home":True}))
        self.assertEqual(match({"on":True, "period":1}), [[1, 2], "", [[1, 2]], [34, 22], [], True])
        self.assertEqual(match({"fin":True}, {"on":False, "us":0})[0], [1, 2])

    def test_break_in_minsk(self):
        raw = [D, "19:10", "Динамо Мн", SAL, "", 902379]
        live = dict(d=D, home=False, o="Динамо Мн", on=True, period=1, intermission=True, us=0, them=3, ts=990)
        def stage(kind, score=None, stamp=995, **changes):
            feed = {} if kind is None else {ds.key("khl",raw):["19:10",score or [3,0],kind,[],stamp]}
            return md.build({"khl":[raw]}, {}, [[dict(live, **changes)], [], []], feed, 1000)[D][0][0][4][1]
        for kind in (None, "", "1", "П"):
            self.assertEqual(stage(kind), "П")
        self.assertEqual(stage("2"), "2")
        self.assertEqual(stage("1", [3,1]), "1")
        self.assertEqual(stage("1", ts=800), "1")
        self.assertEqual(stage("1", intermission=False), "1")
        self.assertEqual(stage("", stamp=0), "")
        self.assertEqual(stage("ОТ", period=4), "П")
        self.assertEqual(stage("Б", period=4), "Б")

    def test_local_schedule_without_protocol_file(self):
        season = {"vhl":[[D, "17:00", "Торос", "Молот", "", 7]]}
        api = SimpleNamespace(season=lambda:season, LIVE={}, TL={},
                              _t_games={"toros":([], [dict(d=D, o="Молот", home=True, us=3, them=1)])})
        with patch.object(md, "PROTOCOLS", Path("/missing-for-test.json")), patch.object(md, "_cache", {}):
            days = md.public(api)
            self.assertIs(md.public(api), days)
            self.assertEqual(days["days"][D][1][0][4][0], [3, 1])
            api.season = lambda: {}
            self.assertEqual(md.public(api), {"days": {}})



class CalendarHTTP(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.cal = {"khl": [ROW, [D, "23:00", "А", "Б", "", 7]],
                    "vhl": [[D, "", "Торос", "Молот", "", 6]],
                    "mhl": [[D, "17:00", "А", "Б", "", 9]]}
        stack.enter_context(patch.multiple(api, DATA=str(self.root), season=lambda: self.cal,
                                           _t_games={}, LIVE={}, TL={}, _cache={}))
        stack.enter_context(patch.object(api, "tg", side_effect=AssertionError("Отправка")))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть")))
        stack.enter_context(patch.object(api.runtime_history, "_board", {}))
        stack.enter_context(patch.object(md, "_cache", {}))
        stack.enter_context(patch.object(ds.board, "rows", {}))
        stack.enter_context(patch.object(md, "PROTOCOLS", self.root / "games.json"))

    def get(self, query="", validator=None):
        # Настоящая обработка HTTP, но обе стороны сокета заменены буферами.
        request = "GET /api/public/matchdays" + query + " HTTP/1.0\r\n"
        if validator is not None:
            request += "If-None-Match: " + validator + "\r\n"
        output = io.BytesIO()
        sock = Mock(makefile=Mock(return_value=io.BytesIO((request + "\r\n").encode())),
                    sendall=output.write)
        api.H(sock, ("127.0.0.1", 1), Mock())
        output.seek(0)
        response = HTTPResponse(Mock(makefile=Mock(return_value=output)))
        response.begin()
        return response.status, response.headers, response.read()

    def test_all_dates_match_complete_season(self):
        self.cal = json.loads(Path(__file__).with_name("season.json").read_text(encoding="utf8"))
        protocols = Path(__file__).resolve().parents[1] / "data" / "league-games.json"
        with patch.object(md, "PROTOCOLS", protocols), patch.object(ds.board, "rows", ds.read_finals(ds.SEED)):
            status, headers, body = self.get()
            expected = md.public(api)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), expected)
            self.assertEqual(list(expected), ["days"])
            counts = {d: list(map(len, day)) for d, day in expected["days"].items()}
            self.assertTrue(counts)
            for d, day in expected["days"].items():
                raw, tag = md.encoded(api, d)
                self.assertEqual(json.loads(raw), {"days": {d: day}, "counts": counts})
                self.assertNotEqual(tag, headers["ETag"])
            self.assertLessEqual(len(md._cache["views"]), md.MAX_VIEWS)

    def test_partial_empty_invalid_and_missing(self):
        for query in ("?date=", "?date=2026-02-29", "?date=20261219", "?date=" + D + "&date=" + D):
            status, headers, _ = self.get(query)
            self.assertEqual(status, 400)
            self.assertNotIn("ETag", headers)
        self.assertFalse(md._cache)
        day = "2028-02-29"
        status, headers, body = self.get("?date=" + day)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"days": {day: [[], [], []]},
                                            "counts": {D: [1, 1, 1], "2026-12-20": [1, 0, 0]}})
        self.cal = {}
        status, headers, body = self.get("?date=" + day, headers["ETag"])
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body), {"days": {}})
        self.assertNotIn("ETag", headers)
        self.assertFalse(md._cache)
        self.cal["khl"] = [ROW]
        self.assertEqual(self.get("?date=" + D)[0], 200)

    def test_revalidation_and_correction_without_new_goal(self):
        query = "?date=" + D
        md.PROTOCOLS.write_text(json.dumps({"g": {"123": GAME}}))
        status, headers, body = self.get(query)
        self.assertEqual(status, 200)
        self.assertEqual(int(headers["Content-Length"]), len(body))
        etag = headers["ETag"]
        self.assertTrue(etag.startswith('W/"'))
        for validator in (etag, '"other", ' + etag[2:], "*"):
            status, headers, raw = self.get(query, validator)
            self.assertEqual((status, headers["ETag"], raw), (304, etag, b""))
            self.assertIn("matchdays;dur=", headers["Server-Timing"])
            self.assertNotIn("Content-Length", headers)
        self.assertEqual(self.get("", etag)[0], 200)
        self.assertEqual(self.get("?date=2026-12-20", etag)[0], 200)
        md.PROTOCOLS.write_text(json.dumps({"g": {"123": dict(GAME, sh=[35, 22])}}))
        os.utime(md.PROTOCOLS, (1700000000, 1700000000))
        status, headers, raw = self.get(query, etag)
        self.assertEqual(status, 200)
        self.assertNotEqual(etag, headers["ETag"])
        self.assertEqual(json.loads(raw)["days"][D][0][0][4][3], [35, 22])
        self.assertEqual(self.get(query, headers["ETag"])[0], 304)
        metrics = api.runtime_history.matchdays_interval()
        self.assertEqual(metrics["requests"], 8)
        self.assertEqual(metrics["unchanged"], 4)
        self.assertEqual(set(metrics), {"requests", "unchanged", "prepare_max_ms", "write_max_ms"})
        self.assertEqual(api.runtime_history.matchdays_interval(), {})

    def test_single_encoding_ttl_and_live_change(self):
        with patch.object(md.time, "monotonic", return_value=100) as clock:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: md.encoded(api, D), range(32)))
            self.assertTrue(all(row is results[0] for row in results))
            clock.return_value = 112
            refreshed = md.encoded(api, D)
            self.assertIsNot(refreshed, results[0])
            self.assertEqual(refreshed, results[0])
            api.LIVE.update(d=D, home=True, o="Адмирал", on=True, us=1, them=1, period=1)
            tag = md.encoded(api, D)[1]
            self.assertNotEqual(tag, refreshed[1])
            api.LIVE.update(intermission=True, ts=md.time.time())
            self.assertNotEqual(tag, md.encoded(api, D)[1])
            previous = md.encoded(api, D)
            ds.board.rows = {ds.key("mhl", self.cal["mhl"][0]): ["17:00", [1, 0], "", [], 0]}
            self.assertNotEqual(md.encoded(api, D), previous)
            previous = md.encoded(api, D)
            api._t_games["toros"] = ([], [dict(d=D, o="Молот", home=True, us=3, them=1)])
            self.assertNotEqual(md.encoded(api, D), previous)
            self.assertEqual(json.loads(md.encoded(api, D)[0])["days"][D][1][0][4][0], [3, 1])


class PublicBoards(unittest.TestCase):
    def setUp(self):
        self.now = int(md.datetime.fromisoformat("2026-12-20T18:00:00+03:00").timestamp())
        self.game = ["2026-12-20", "17:00", "Северсталь", "СКА", "", 902374]
        self.key = ds.key("khl", self.game)
        self.event = dict(khl_id=902374, outer_stage_id=1436, team_a={"name":"Северсталь"},
                          team_b={"name":"СКА"}, score="2:3", period=2, start_at=(self.now-3600)*1000,
                          game_state_key="in_progress", scores={"first_period":"1:1","second_period":"1:2"})

    def feed(self, **updates):
        return ds.mobile("khl", [self.game], [{"event":dict(self.event, **updates)}], self.now)

    def test_events_identity_and_pregame(self):
        for updates in (dict(game_state_key="not_yet_started", score="0:0"), dict(game_state_key="postponed"),
                        dict(khl_id=902376), dict(outer_stage_id=1440), dict(team_b={"name":"Сибирь"}),
                        dict(start_at=(self.now-86400)*1000), dict(score="x:y"),
                        dict(score="1:1", game_state_key="finished"), dict(score="0:0", period=0)):
            self.assertFalse(self.feed(**updates))
        self.assertEqual(self.feed(score="0:0", period=1)[self.key][1:3], [[0,0],"1"])
        self.assertEqual(self.feed(period=10)[self.key][2], "П")
        self.assertEqual(self.feed(period=4)[self.key][2], "ОТ")
        self.assertEqual(self.feed(period=5)[self.key][2], "Б")
        self.assertEqual(self.feed(game_state_key="finished",scores={"bullitt":"0:1"})[self.key][2],"Б")

    def test_mhl_match_by_day_and_pair(self):
        game = list(self.game)
        game[5] = 504
        event = dict(self.event, outer_stage_id=1440, khl_id=903522)
        data = ds.mobile("mhl", [game], [{"event":event}, {}, {"event":None}], self.now)
        self.assertEqual(data[ds.key("mhl",game)][1:3], [[2,3],"2"])
        self.assertFalse(ds.mobile("mhl",[game],[{"event":self.event}], self.now))

    def test_archive_and_protocol_priority(self):
        snapshot = ds.read_finals(ds.SEED)
        self.assertTrue(snapshot)
        for name, expected in (("khl|2026-12-20|902374|Северсталь|СКА", [[6,5],"ОТ"]),
                               ("vhl|2026-12-20|494|Молот|Нефтяник", [[3,2],""]),
                               ("mhl|2026-12-20|503|Локо|Сахалинские Акулы", [[5,2],""])):
            self.assertEqual(snapshot[name][1:3], expected)
        feed = {ds.key("khl",ROW):["14:30",[0,1],"1",[],self.now]}
        match = md.build({"khl":[ROW]}, {"123":GAME}, [[],[],[]], feed, self.now)[D][0][0]
        self.assertEqual(match[4][0],[2,1])
        self.assertEqual(match[4][4],GAME["gl"])

    def test_vhl_site(self):
        html = '''<div class="calendar-page__day"><div class="calendar-page__day-date">20 Декабря</div>
            <div class="calendar-page__match calendar-page__match--win-home">
            <a href="https://online.vhlru.ru/online/904489.html"></a>
            <div class="calendar-page__match-num">№494</div>
            <img src="https://img.khl.ru/teams/ru/1430/32/60.png">
            <div class="calendar-page__match-team-name">Молот</div>
            <div class="calendar-page__match-score_total">3:2</div>
            <img src="https://img.khl.ru/teams/ru/1430/108/60.png">
            <div class="calendar-page__match-team-name">Нефтяник</div></div></div>'''
        game=["2026-12-20","15:00","Молот","Нефтяник","Пермь",494]
        name=ds.key("vhl",game)
        ids,finals=ds.vhl_calendar([game],html)
        self.assertEqual(finals[name][1],[3,2])
        self.assertFalse(ds.vhl_calendar([game],html.replace("Декабря","Января"))[0])
        self.assertFalse(ds.vhl_calendar([game],html.replace("Молот","Торос"))[0])
        block='''<div class="frontpage_calendar__match swiper-slide">
        <img src="//img.khl.ru/teams/ru/1430/32/90.png">
        <div class="frontpage_calendar__match-status">2 период</div>
        <p><span>1</span>:<span>3</span></p>
        <img src="//img.khl.ru/teams/ru/1430/108/90.png">
        <a href="904489.html">Просмотр</a>'''
        active=ds.vhl_online(ids,block,self.now)
        self.assertEqual(active[name],["",[1,3],"2",[],self.now])
        # В резервном табло одна ссылка включает счёт, вторая открывает протокол.
        alt=block.replace("<p>", '<p><a href="/report/1430/?idgame=904489">').replace("</p>", "</a></p>")
        alt=alt.split('<a href="904489.html">')[0]
        self.assertEqual(ds.vhl_online(ids,alt,self.now),active)
        for bad in ("начало матча","матч отменен",""):
            self.assertFalse(ds.vhl_online(ids,block.replace("2 период",bad),self.now))
        self.assertFalse(ds.vhl_online(ids,block.replace("904489","904490"),self.now))
        self.assertFalse(ds.vhl_online(ids,block.replace("1430/32/","1430/31/"),self.now))
        self.assertFalse(ds.vhl_online(ids,block.replace("2 период","матч завершен"),self.now)[name][4])

    def test_vhl_final_extra(self):
        game = ["2026-12-20", "15:00", "Горняк-УГМК", "Динамо СПб", "", 498]
        name = ds.key("vhl", game)
        final = '''<div class="frontpage_calendar__match swiper-slide">
            <img src="/teams/ru/1430/32/90.png"><img src="/teams/ru/1430/108/90.png">
            <div class="frontpage_calendar__match-status">Матч завершён</div>
            <p><span>2</span>:<span>3</span></p><a href="904493.html">Протокол</a>'''
        ot = final + '<span class="frontpage_calendar__match-ots">ОТ</span>'
        def run(primary, backup):
            obj = ds.Board()
            obj.rows = {}
            obj.mapping = {"904493": [name, ["32","108"]]}
            obj.due["calendar"] = self.now+300
            pages = {ds.ONLINE: primary}
            if backup is not None:
                pages[ds.VHL] = backup
            obj.tick({"vhl": [game]}, self.now, pages.__getitem__)
            return obj.rows[name]
        for mark in ("ОТ", "Б"):
            self.assertEqual(run(final, ot.replace("ОТ", mark)), ["15:00",[2,3],mark,[],0])
        for bad in (None, final, ot.replace("904493","904494"), ot.replace(">3<",">1<"),
                    ot.replace("Матч завершён","Овертайм"), ot.replace("/32/","/44/")):
            self.assertEqual(run(final, bad), ["15:00",[2,3],"",[],0])
        self.assertEqual(run(ot, ot.replace("ОТ","Б"))[2], "ОТ")
        self.assertEqual(run(final.replace("Матч завершён","3 период"), ot)[2:], ["3",[],self.now])

    def test_update_expiry_restart_and_no_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj=ds.Board(Path(tmp)/"empty.json")
            obj.restore(tmp)
            cal={"khl":[self.game]}
            req=Mock(return_value=json.dumps([{"event":self.event}]))
            obj.tick(cal,self.now,req)
            def row(now):
                return md.build(cal,{},[[],[],[]],obj.rows,now)["2026-12-20"][0][0][4]
            self.assertEqual(row(self.now),[[2,3],"2",[[1,1],[1,2]],[],[],True])
            n=req.call_count
            obj.tick(cal,self.now+5,req)
            self.assertEqual(req.call_count,n)
            self.assertIsNone(row(self.now+ds.FRESH+1))
            obj.merge(self.feed(game_state_key="finished",score="6:5",scores={"overtime":"1:0"}))
            obj.persist()
            self.assertEqual(row(self.now)[:2],[[6,5],"ОТ"])
            obj=ds.Board(Path(tmp)/"empty.json")
            obj.restore(tmp)
            obj.merge(self.feed(score="4:4"))
            self.assertEqual(row(self.now+3700),[[6,5],"ОТ",[],[],[],False])

    def test_break_does_not_restart_the_same_period(self):
        obj = ds.Board()
        obj.rows = {}
        def step(offset, **updates):
            change = self.feed(**updates)
            if change[self.key][4]:
                change[self.key][4] += offset
            obj.merge(change)
            return obj.rows[self.key]
        pause = step(0, period=10)
        self.assertEqual(step(25), pause)
        self.assertEqual(step(55), pause)
        self.assertEqual(step(60, period=3)[2], "3")
        obj.rows.clear()
        self.assertEqual(step(65, period=10)[2], "П")
        self.assertEqual(step(75, score="3:3", scores={"first_period":"1:1","second_period":"2:2"})[1:3], [[3,3],"2"])
        self.assertEqual(step(90, period=10, score="3:3", scores={"first_period":"1:1","second_period":"2:2"})[2], "П")
        self.assertEqual(step(95, game_state_key="finished")[4], 0)
        obj.rows.clear()
        step(0, period=10)
        self.assertEqual(step(ds.FRESH+1)[2], "2")

    def test_live_drop_requires_second_observation(self):
        obj = ds.Board()
        obj.rows = {}
        def read(offset, score, state="in_progress"):
            row = self.feed(score=score, period=1, scores={"first_period":score},
                            game_state_key=state)[self.key]
            if row[4]:
                row[4] += offset
            obj.merge({self.key:row})
            return obj.rows[self.key]
        # Минск: на один опрос источник списка вернулся к старому счёту.
        good = read(0, "2:0")
        self.assertEqual(read(25, "1:0"), good)
        self.assertEqual(read(25, "1:0"), good)
        self.assertEqual(read(50, "2:0")[3], [[2,0]])
        self.assertEqual(read(75, "1:0")[1], [2,0])
        self.assertEqual(read(100, "1:0")[1:4], [[1,0],"1",[[1,0]]])
        self.assertEqual(read(125, "1:1")[1], [1,1])
        self.assertEqual(read(150, "1:0")[1], [1,1])
        self.assertEqual(read(175, "1:0", "finished")[1:], [[1,0],"",[[1,0]],0])
        obj.rows.clear()
        self.assertEqual(read(200, "2:2")[1], [2,2])
        self.assertEqual(read(225, "2:1")[1], [2,2])
        self.assertEqual(read(250, "1:2")[1], [2,2])  # другая сторона
        self.assertEqual(read(275, "1:3")[1], [1,3])  # отмену подтвердили, гости забили
        self.assertEqual(read(260, "2:4")[1], [1,3])  # запоздалый снимок
        self.assertEqual(read(275+ds.FRESH+1, "1:2")[1], [1,2])

    def test_retracted_score_needs_confirmation_before_return(self):
        obj = ds.Board()
        obj.rows = {}
        def read(t, score, final=False):
            obj.merge({self.key: ["19:10", score, "" if final else "3", [], 0 if final else t]})
            return obj.rows[self.key]
        # 45:09 в Минске. После просмотра на один опрос вернулось снятое 5:2.
        read(100, [5, 2])
        read(125, [5, 1])
        corrected = read(150, [5, 1])
        self.assertEqual(corrected[1], [5, 1])
        self.assertEqual(read(175, [5, 1])[4], 175)
        self.assertEqual(read(200, [5, 2])[1:], [*corrected[1:4], 175])
        self.assertEqual(read(225, [5, 1])[1], [5, 1])
        self.assertEqual(read(250, [5, 2])[1], [5, 1])
        self.assertEqual(read(250, [5, 2])[1], [5, 1])
        self.assertEqual(read(275, [5, 2])[1], [5, 2])
        read(300, [5, 1])
        read(325, [5, 1])
        self.assertEqual(read(350, [6, 1])[1], [6, 1])
        read(375, [5, 1])
        read(400, [5, 1])
        self.assertEqual(read(425, [6, 1], final=True)[1], [6, 1])

    def test_stale_response_not_relabelled_as_fresh(self):
        with patch.object(ds.urllib.request, "urlopen") as connect:
            reply = connect.return_value.__enter__.return_value
            reply.headers = {"Age": str(ds.FRESH + 1)}
            with self.assertRaises(ValueError):
                ds.fetch(ds.ONLINE)
            reply.read.assert_not_called()

    def test_midnight_continues_previous_event(self):
        now=int(md.datetime.fromisoformat("2026-12-21T00:10:00+03:00").timestamp())
        game=list(self.game)
        game[1]="21:40"
        event=dict(self.event,start_at=(now-9000)*1000)
        obj=ds.Board()
        obj.rows={}
        get=Mock(return_value=json.dumps([{"event":event}]))
        obj.tick({"khl":[game]},now,get)
        self.assertIn(self.key,obj.rows)
        self.assertLessEqual(obj.due["khl","2026-12-20"],now+30)


if __name__ == "__main__":
    unittest.main()
