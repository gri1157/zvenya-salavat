"""Выездное дерби 16.12.2026. Запуск с --json печатает хронологию без доступа к сети.

В фикстуре 245 наблюдений до 01:26 Уфы. В changes хранятся только изменения
с предыдущего опроса, ссылки на записи — индексы в соответствующих массивах.
Для КХЛ воспроизводятся в том числе предварительные голы без автора и правки.
Исходные HTML СЭ не архивировались. Восстанавливаем вход после разбора по
публичной ленте /live, включая 00:00 и пропажу гола после финала. Архивные
моменты наблюдений не равны времени публикации, опроса ботом или отправки.
"""
import json
import os
import re
import socket
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as path, patch.dict(os.environ, clear=True, ZV_DATA=path, BOT_TOKEN="fake"):
    import api

DATA = json.loads((Path(__file__).parent / "fixtures" / "derby_1612.json").read_text(encoding="utf-8"))
DAY = "2026-12-16"
KICK = DATA["event"]["start_at"] // 1000
GAME = dict(o="Ак Барс", home=False, kickoff=KICK, deadline=KICK - 600)
EXPECTED = ["1:0", "1:1", "2:1", "2:2", "2:3", "3:3", "4:3", "4:4", "5:4", "6:4", "6:5"]
AUTHORS = ["Галимов", "Алалыкин", "Якупов", "Броссо", "Жаровский", "Дадонов",
           "Зернов", "Сучков", "Миллер", "Зернов", "Маджо"]
CHANNELS = {111: "private", -1111: "group"}


def event_doc(frame, elapsed):
    # Статистика взята из полного протокола. Момент её доступности
    # реконструирован по первому снимку перерыва и официального финала.
    rows = [{"text": line} for t, line in DATA["text_events"] if t <= elapsed]
    event = dict(DATA["event"], game_state_key=frame["khl_state"], period=frame["khl_period"],
                 score=frame["khl_score"], goals=[DATA["goals"][i] for i in frame["goals"]],
                 violations=[DATA["penalties"][i] for i in frame["penalties"]], text_events=rows)
    return {"event": deepcopy(event)}


def code(period, rest, final):
    if final:
        return "finished"
    if rest:
        return {1: "break_first", 2: "break_second", 3: "break_third"}[period]
    return {0: "not-started", 1: "1st-period", 2: "2st-period", 3: "3st-period"}[period]


def sources(frame):
    h, a = map(int, frame["se_score"].split(":"))
    status = code(frame["se_period"], frame["se_break"], frame["se_final"])
    se = dict(period=frame["se_period"], state=dict(code=status, home=h, guest=a, type="", ot=0),
              goals=[tuple(DATA["se_goals"][i]) for i in frame["se_goals"]],
              pens=[tuple(DATA["se_pens"][i]) for i in frame["se_pens"]], stats=deepcopy(frame["se_stats"]))
    out = {"СЭ": se}
    for source, (score, period, rest, final) in frame["boards"].items():
        # Поле sources в приложении всегда показывает сначала «Салават».
        a, h = map(int, score.split(":"))
        out[source] = dict(code=code(period, rest, final), period=period, h=h, a=a, x="",
                           score_only=True, home=False, goals=[], pens=[])
    return out


def message_kind(text):
    title = text.splitlines()[0].lower().replace("ё", "е")
    for token, kind in (("отменен", "cancel"), ("исправление", "cancel"), ("матч начинается", "start"),
                        ("начался", "period"), ("итоги матча", "stats"), ("итоги", "period_stats"),
                        ("удаление", "penalty"), ("матч окончен", "final"), ("лучший игрок", "vote"),
                        ("твой прогноз", "forecast"), ("гол", "goal"), ("счет по табло", "goal")):
        if token in title:
            return kind
    return "other"


def replay(official=True, restart=True, duplicate=False, *, outage=False, synthetic_media=False):
    """Настоящие live_tick, push, файлы квитанций. Последний шаг tg подменён в обоих каналах."""
    frame = {}
    messages = []
    edits = []
    restarts = []
    boards = []
    media = []
    now = KICK

    def telegram(method, **params):
        channel = CHANNELS[params["chat_id"]]
        clock = datetime.fromtimestamp(now, api.UFA)
        text = params.get("text")
        if method == "sendMessage":
            mid = len(messages) + 1
            match = re.search(r"Ак Барс (\d+:\d+) Салават Юлаев", text)
            messages.append(dict(date=clock.date().isoformat(), time=clock.strftime("%H:%M:%S"),
                                 kind=message_kind(text), score=match[1] if match else None,
                                 text=text, edited=False, channel=channel))
        elif method == "editMessageText":
            mid = params["message_id"]
            message = messages[mid - 1]
            if message["channel"] != channel:
                raise AssertionError("Правка в чужом чате")
            edits.append(dict(time=clock.isoformat(), channel=channel, score=message["score"], text=text))
            message.setdefault("original", message["text"])
            message.update(text=text, edited=True)
        elif method == "editMessageMedia" and synthetic_media:
            mid = params["message_id"]
            message = messages[mid - 1]
            # Сравниваем отправляемый JSON и подпись после восстановления квитанции.
            clip = json.loads(api._tg_payload(params)[0])["media"]
            original = json.loads(api._tg_payload({"text": message["text"]})[0])
            if (message["channel"] != channel or message["kind"] != "goal" or
                    clip["caption"] != original["text"] or clip["media"] != "fake:" + message["score"]
                    or clip.get("caption_entities") != original["entities"]):
                raise AssertionError("Неверная привязка повтора или подпись")
            media.append((channel, message["score"]))
        else:
            raise AssertionError("Неожиданный вызов Telegram " + method)
        return {"ok": True, "result": {"message_id": mid}}

    def khl(day, game):
        if official and not (outage and 4259 <= now - KICK <= 4740):
            return api.khl_live.parse(event_doc(frame, now - KICK), day, game)
        return None

    def read(team, day, jobs):
        result = sources(frame)
        if "КХЛ" in jobs:
            result["КХЛ"] = jobs["КХЛ"]()
        if duplicate and len(result["СЭ"]["goals"]) == 4:
            # Только для дополнительного теста. В самих снимках этой строки нет.
            result["СЭ"]["goals"].insert(2, result["СЭ"]["goals"][1])
        return result

    with ExitStack() as stack:
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ, clear=True, ZV_DATA=folder, ZV_OWNER_ID="111"))
        stack.enter_context(patch.multiple(api, DATA=folder, TOKEN="fake", APP="https://example.test",
                                           PAGE=os.path.join(folder, "index.html"), BOT_NAME={"v": "test_bot"},
                                           BOTLOG=[], _cache={}, LIVE={}, TL={}, _GOAL_SENDING={}))
        guards = [stack.enter_context(patch.object(obj, method, side_effect=AssertionError("Сеть отключена")))
                  for obj, method in ((api.urllib.request, "urlopen"), (socket.socket, "connect"))]
        stack.enter_context(patch.object(api.time, "time", side_effect=lambda: now))
        stack.enter_context(patch.object(api.time, "sleep"))
        stack.enter_context(patch.object(api, "tg", side_effect=telegram))
        stack.enter_context(patch.object(api, "read_sources", side_effect=read))
        if hasattr(api, "khl_live"):
            stack.enter_context(patch.object(api.khl_live, "read", side_effect=khl))
        ours = {p.split()[-1] for p in DATA["roster"]}
        for name, value in (("calendar", {DAY: GAME}), ("_goal_file", ""), ("chat_mk", {}),
                            ("our_surnames", ours), ("sr_match_id", None), ("sm_goals", [])):
            stack.enter_context(patch.object(api, name, return_value=value))
        for store, doc in (("subs", {"111": {"on": True}}), ("groups", {"-1111": {"on": True}}),
                           ("lineups", {DAY: dict(ok=True, roster=DATA["roster"])}),
                           ("game", {"111": {"picks": {DAY: dict(gf=5, ga=6, w="O")}}})):
            api.load(store).update(doc)
            api.save(store)
        for elapsed in DATA["polls"]:
            now = KICK + elapsed
            frame.update(DATA["changes"].get(str(elapsed), {}))
            if restart and elapsed in (1079, 4379, 6839, 8818, 8999, 9779):
                # Новый цикл с сохранённым каталогом, без кэша и табло в памяти.
                api._cache.clear()
                api.LIVE.clear()
                api.BOTLOG.clear()
                restarts.append(elapsed)
            api.live_tick(now)
            if api.LIVE.get("period"):
                state = dict(score=f"{api.LIVE['them']}:{api.LIVE['us']}", period=api.LIVE["period"],
                             final=api.LIVE.get("fin", False), source=api.LIVE.get("source"))
                if not boards or boards[-1]["state"] != state:
                    boards.append(dict(offset=elapsed, state=state))
        if synthetic_media:
            # Отдельный сценарий после финала. Условные file_id, без загрузки настоящих MP4.
            for score in EXPECTED:
                them, us = map(int, score.split(":"))
                with patch.object(api, "_goal_file", return_value="fake:" + score):
                    for _ in range(2):
                        api.replay_attached("sal", DAY, us, them)
        for guard in guards:
            guard.assert_not_called()
        live = deepcopy(api.LIVE)
    counts = {key: dict(Counter(m["kind"] for m in messages if m["channel"] == key))
              for key in CHANNELS.values()}
    return dict(messages=messages, counts=counts, live=live, ticks=len(DATA["polls"]), boards=boards, media=media,
                edits=len(edits), updates=edits, restarts=len(restarts), restart_offsets=restarts)


def normalize_spelling(name):
    return name.replace("Маджио", "Маджо")


class Derby(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.official = replay(True)
        cls.fallback = replay(False)

    def assert_scoreboard(self, run):
        live = run["live"]
        self.assertEqual((live["d"], live["fin"], live["them"], live["us"]), (DAY, True, 6, 5))
        self.assertEqual([f"{g['them']}:{g['us']}" for g in live["goals"]], EXPECTED)
        self.assertEqual([g["t"] for g in live["goals"]],
                         [210, 379, 442, 1224, 1765, 1921, 2445, 2479, 3103, 3258, 3457])
        for goal, name in zip(live["goals"], AUTHORS):
            self.assertIn(name, normalize_spelling(goal["who"]))
        steps = [(["0:0"] + EXPECTED).index(row["state"]["score"]) for row in run["boards"]]
        self.assertEqual(steps, sorted(steps))
        for channel, totals in run["counts"].items():
            with self.subTest(channel=channel):
                self.assertEqual(totals.get("cancel", 0), 0)
                self.assertEqual(totals.get("other", 0), 0)
                self.assertEqual(totals.get("period"), 3)
                self.assertEqual(totals.get("forecast", 0), int(channel == "private"))
                for kind in ("start", "final", "vote"):
                    self.assertEqual(totals.get(kind), 1, kind)
                rows = [m for m in run["messages"] if m["channel"] == channel]
                goals = [m for m in rows if m["kind"] == "goal"]
                self.assertEqual([m["score"] for m in goals], EXPECTED)
                for m, name in zip(goals, AUTHORS):
                    self.assertIn(name, normalize_spelling(m["text"]))
                    self.assertNotRegex(m.get("original", m["text"]), r"⏱\s*0+:00")
                end = next(i for i, m in enumerate(rows) if m["kind"] == "final")
                self.assertEqual(rows[end]["score"], "6:5")
                self.assertFalse([m["kind"] for m in rows[end:] if m["kind"] in ("goal", "period", "penalty")])

    def test_khl_and_fallback(self):
        for mode, run in [("official", self.official), ("fallback", self.fallback)]:
            with self.subTest(mode=mode):
                self.assertEqual((run["ticks"], run["restarts"]), (245, 6))
                self.assert_scoreboard(run)

    def test_incomplete_secondary_stats(self):
        per = self.fallback["live"]["per"]
        self.assertTrue(per["provisional"])
        self.assertEqual(per["now"], {"sog": [34, 32]})
        for m in self.fallback["messages"]:
            if m["kind"] == "stats":
                self.assertIn("Предварительные данные", m["text"])
                self.assertNotIn("9:15", m["text"])

    def test_synthetic_repeated_se_row_without_restart(self):
        self.assert_scoreboard(replay(False, restart=False, duplicate=True))

    def test_synthetic_khl_outage_goals_five_and_six(self):
        self.assert_scoreboard(replay(outage=True))

    def test_synthetic_telegram_replays(self):
        run = replay(synthetic_media=True)
        self.assertEqual(run["messages"], self.official["messages"])
        self.assertCountEqual(run["media"], [(channel, score) for channel in CHANNELS.values() for score in EXPECTED])

    def test_khl_assists(self):
        goals = self.official["live"]["goals"]
        self.assertEqual([[s.split()[-1] for s in goal["a"]] for goal in goals],
                         [[], [], [], ["Ремпал", "Алексеев"], ["Маджио"], ["Миллер", "Арефьев"],
                          ["Денисенко", "Миллер"], ["Цулыгин", "Шипачёв"], ["Зернов", "Денисенко"],
                          ["Денисенко", "Галимов"], ["Ефремов"]])
        for m in self.official["messages"]:
            if m["kind"] == "goal":
                goal = goals[EXPECTED.index(m["score"])]
                for player in goal["a"]:
                    self.assertIn(player, m["text"])
                if m["score"] == "1:0":
                    self.assertNotRegex(m["text"], "Сем[её]нов|Терехов")

    def test_khl_penalties(self):
        pens = self.official["live"]["pens"]
        self.assertEqual(len(pens), 14)
        self.assertEqual(sum(p["t"] == 3600 for p in pens), 5)
        # У КХЛ сумма 14 поимённых удалений отличается от итогов на 2 минуты у обеих команд.
        self.assertEqual([sum(p["min"] for p in pens if p["mine"] == mine) for mine in (True, False)], [29, 13])
        self.assertEqual([p["who"] for p in pens if p["t"] == 3080], ["Никита Щербаков"])
        self.assertEqual([p["mine"] for p in pens if "Галимов" in p["who"]], [False])
        for channel in CHANNELS.values():
            notices = [m["text"] for m in self.official["messages"]
                       if m["channel"] == channel and m["kind"] == "penalty"]
            self.assertEqual(len(notices), 9)
            self.assertNotRegex("\n".join(notices), "Шипач[её]в|Якупов|60:00")
            self.assertIn("Щербаков", "\n".join(notices))

    def test_late_second_minor_updates_feed_without_second_notice(self):
        # Моделируем позднюю расшифровку одного удаления на уже записанной игре.
        original = event_doc
        seen = 0

        def with_quote(frame, elapsed):
            nonlocal seen
            doc = original(frame, elapsed)
            e = doc["event"]
            team = e["team_b"]
            for v in e["violations"]:
                if v["time"] != 3080:
                    continue
                seen += 1
                if seen == 1:
                    continue
                for row in e["violations"]:
                    row["violator"]["shirt_number"] = 9 if row is v else 10
                team.update(players=[dict(v["violator"], match_stats=[dict(id="pim", val=4)])],
                            pim=2 + sum(p["penalty_time"] for p in e["violations"] if p["violator"]["team_id"] == team["id"]))
                v["quote"] = dict(description=f"Удаление. Щербаков Никита (Салават Юлаев). {description}")
            return doc

        for description in ("2 мин. Удар клюшкой. 2 мин. Подножка.", "4 мин. Удар клюшкой."):
            seen = 0
            with self.subTest(description=description), patch(__name__ + ".event_doc", side_effect=with_quote):
                updated = replay(True)
                self.assertEqual([p["min"] for p in updated["live"]["pens"] if p["t"] == 3080], [4])
                self.assertEqual(updated["messages"], self.official["messages"])
                self.assertEqual(updated["updates"], self.official["updates"])

    def test_periods_and_stats(self):
        per = self.official["live"]["per"]
        self.assertEqual([p["sc"] for p in per["ps"]], [[1, 2], [3, 3], [5, 6]])
        self.assertEqual([p["v"]["sog"] for p in per["ps"]], [[14, 10], [10, 10], [10, 12]])
        self.assertEqual([p["v"]["pim"] for p in per["ps"]], [[5, 5], [4, 2], [22, 8]])
        self.assertEqual(per["now"], dict(sog=[34, 32], pim=[31, 15], fo=[18, 34],
                                          blk=[26, 17], hit=[10, 8], pp=[1, 2]))
        for totals in self.official["counts"].values():
            self.assertEqual((totals.get("period_stats"), totals.get("stats")), (3, 1))
        for m in self.official["messages"]:
            if m["kind"] == "stats":
                self.assertIn("32:34", m["text"])
                self.assertIn("15:31", m["text"])
                self.assertEqual(m["date"], "2026-12-17")


if __name__ == "__main__":
    if sys.argv[1:] == ["--json"]:
        print(json.dumps({"official": replay(True), "fallback": replay(False)}, ensure_ascii=False))
    else:
        unittest.main()
