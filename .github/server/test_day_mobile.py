"""Карточка матча КХЛ и МХЛ. Все ответы автономны, без Telegram и сети."""
import json
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import day_mobile as mobile
import day_scores as ds


DAY = "2026-12-20"
START = int(datetime.fromisoformat(DAY+"T17:00:00+03:00").timestamp())
ROW = [DAY, "17:00", "Северсталь", "СКА", "Череповец", 902374]
MHL = [DAY, "", "Локо", "Сахалинские Акулы", "Ярославль", 503]


def team(name, tid, shots):
    return dict(name=name, id=tid, khl_id=tid+5, shots=shots, hits=3, shots_all=20, vbr=6, pim=2)


def goal(n, score, home=True, p=1):
    return dict(time=n, period=p, score=score, status="В равенстве", status_abbr="рав",
                author=dict(team_id=42 if home else 44, name="Иванов Иван А.", shirt_number=19),
                assistants=[dict(name="Смирнов Сергей", shirt_number=3), dict(name="Петров Пётр", shirt_number=20)])


def game(lg, row, event_id=3001655):
    return dict(id=event_id, khl_id=row[5] if lg == "khl" else 903521, outer_stage_id=ds.STAGE[lg],
                team_a=team(row[2], 42, 12), team_b=team(row[3], 44, 5),
                start_at=START*1000, score="1:0", game_state_key="finished", period=-1,
                scores=dict(first_period="1:0", second_period="0:0", third_period="0:0"),
                goals=[goal(60, "1:0")], violations=[], text_events=[])


class DayMobile(unittest.TestCase):
    def test_khl_four_minutes_in_quote(self):
        # Спартак — Динамо М, 22.12. На 24:13 в ленте 2, в описании эпизода и у игрока 4.
        row = ["2026-12-22", "19:46", "Спартак", "Динамо М", "Москва", 902380]
        start = int(datetime.fromisoformat("2026-12-22T19:46:00+03:00").timestamp())
        self.card = dict(game("khl", row, 3001679), start_at=start*1000)
        self.schedule = [dict(event=self.card)]
        player = dict(name="Швец-Роговой Артём", team_id=44, shirt_number=57)
        skater = dict(player, match_stats=[dict(id="pim", val=4)])
        self.card["team_b"].update(pim=4, players=[skater])
        reason = "Игра высоко поднятой клюшкой"
        desc = f"Удаление. Швец-Роговой Артём (Динамо М). 4 мин. {reason}."
        pen = dict(time=1453, period=2, penalty_time=2, penalty_reason=reason,
                   violator=player, quote=dict(description=desc))

        def penalties(*rows):
            self.card["violations"] = list(rows)
            return [(p["time"], p["side"], p["num"], p["min"], p["reason"])
                    for p in self.read(row=row, now=start+8000)["pens"]]

        short = ("24:13", 1, 57, 2, reason)
        full = ("24:13", 1, 57, 4, reason)
        self.assertEqual(penalties(pen), [full])
        self.assertEqual(penalties(dict(pen, penalty_time=4)), [full])
        self.assertEqual(penalties(pen, dict(pen, quote=None)), [short, short])
        for bad in (desc.replace("Динамо М", "Спартак"), desc.replace(reason, "Подножка"),
                    desc.replace("4 мин.", "2 мин."), desc.replace("Артём", "Александр")):
            self.assertEqual(penalties(dict(pen, quote=dict(description=bad))), [short])
        skater["match_stats"][0]["val"] = 2
        self.assertEqual(penalties(pen), [short])
        skater["match_stats"][0]["val"] = 4
        self.card["team_b"]["pim"] = 2
        self.assertEqual(penalties(pen), [short])
        # Два кандидата и лишь две недостающие минуты. Не выбирать удаление наугад.
        self.card["team_b"]["pim"] = skater["match_stats"][0]["val"] = 6
        self.assertEqual([p[3] for p in penalties(pen, dict(pen, time=1500))], [2, 2])

    def test_khl_final_combined_minor_and_misconduct(self):
        # Спартак — Динамо М, 22.12. На 60:00 три строки с общей цитатой.
        row = ["2026-12-22", "19:46", "Спартак", "Динамо М", "Москва", 902380]
        start = int(datetime.fromisoformat("2026-12-22T19:46:00+03:00").timestamp())
        self.card = dict(game("khl", row, 3001679), start_at=start*1000)
        self.schedule = [dict(event=self.card)]
        home = dict(name="Комтуа Максим", team_id=42, shirt_number=10)
        away = dict(name="Шафигуллин Булат", team_id=44, shirt_number=29)
        personal = dict(id="pim", val=28)
        self.card["team_a"].update(pim=28, players=[dict(home, match_stats=[personal])])
        summary = dict(text="Статистика 3-го периода: Штраф: 28-2")
        self.card["text_events"] = [summary]
        major = "Дисциплинарный штраф до конца матча"
        text = (f"Удаление. Комтуа Максим (Спартак). 4 мин. Удар клюшкой. 20 мин. {major} "
                "и Шафигуллин Булат (Динамо М) 2 мин. Удар клюшкой.")
        pen = dict(time=3600, period=3, penalty_time=2, penalty_reason="Удар клюшкой",
                   violator=home, quote=dict(id=2979747, description=text))
        other = dict(pen, violator=away)
        rows = [dict(pen, penalty_time=20, penalty_reason=major), pen, other,
                dict(pen, time=3229, quote=None), dict(pen, time=3087, quote=None)]
        self.card["violations"] = rows

        def last():
            return sorted((x["side"], x["min"]) for x in self.read(row=row, now=start+8000)["pens"]
                          if x["time"] == "60:00")

        short = [(0, 2), (0, 20), (1, 2)]
        for _ in range(2):
            self.assertEqual(last(), [(0, 4), (0, 20), (1, 2)])
            self.assertEqual(pen["penalty_time"], 2)
        for item, field, value in ((personal, "val", 26), (self.card["team_a"], "pim", 26),
                                   (summary, "text", "Статистика 3-го периода: Штраф: 26-2"),
                                   (other, "quote", dict(pen["quote"], id=99)),
                                   (pen, "penalty_reason", "Подножка")):
            with patch.dict(item, {field: value}):
                self.assertEqual(last(), short)
        with patch.dict(self.card, game_state_key="in_progress", period=3):
            self.assertEqual(last(), short)
        rows.append(dict(pen))
        self.assertEqual(last(), [(0, 2), *short])

    def test_two_different_minors_in_one_khl_violation(self):
        # Минск, 21.12, 33:59. Мобильная строка содержит лишь первую из двух причин.
        player = dict(name="Усов Илья", team_id=42, shirt_number=80)
        skater = dict(player, match_stats=[dict(id="pim", val=4)])
        self.card["team_a"].update(pim=4, players=[skater])
        self.card["team_b"]["pim"] = 0
        reason = "Неспортивное поведение"
        desc = "Удаление. Усов Илья (Северсталь). 2 мин. Неспортивное поведение. 2 мин. Задержка соперника."
        pen = dict(time=2039, period=2, penalty_time=2, penalty_reason=reason,
                   violator=player, quote=dict(description=desc))
        self.card["violations"] = [pen]
        r = self.read()
        self.assertEqual([(p["time"], p["min"], p["reason"]) for p in r["pens"]],
                         [("33:59", 4, "Неспортивное поведение (2 мин) + Задержка соперника (2 мин)")])
        self.assertEqual(r["stats"]["pim"], [4, 0])
        for bad in (None, {}, dict(description=desc.replace("Северсталь", "СКА")),
                    dict(description=desc.replace("Усов", "Носов")), dict(description=desc+" 2 мин. Грубость."),
                    dict(description=desc.replace("Задержка", "<b>Задержка"))):
            self.card["violations"] = [dict(pen, quote=bad)]
            self.assertEqual(self.read()["pens"][0]["min"], 2)
        self.card["violations"] = [pen, dict(pen, penalty_reason="Задержка соперника")]
        self.assertEqual([p["min"] for p in self.read()["pens"]], [2, 2])
        self.card["violations"] = [pen]
        skater["match_stats"][0]["val"] = 2
        self.assertEqual(self.read()["pens"][0]["min"], 2)
        skater["match_stats"][0]["val"] = 4
        self.card["team_a"]["pim"] = 2
        self.assertEqual(self.read()["pens"][0]["min"], 2)

    def test_two_minors_same_clock_and_late_split(self):
        # Барыс — Динамо М, 29.12, 05:56. Встречный штраф не меняется.
        row = [DAY, "17:00", "Барыс", "Динамо М", "Астана", 902411]
        self.card = game("khl", row)
        self.schedule = [dict(event=self.card)]
        away = dict(team_id=44, name="Прохоров Даниил А.", shirt_number=25)
        home = dict(team_id=42, name="Масси Джейк", shirt_number=2)
        stat = dict(id="pim", val=4)
        self.card["team_b"].update(pim=4, players=[dict(away, match_stats=[stat])])
        self.card["text_events"] = [dict(text=f"Статистика {n}-го периода: Штраф: {s}")
                                    for n, s in enumerate(["2-4", "0-0", "0-0"], 1)]
        desc = "Удаление. Прохоров Даниил А. (Динамо М). 2 мин. Атака вратаря и 2 мин. Грубость."
        pen = dict(time=356, period=1, penalty_time=2, penalty_reason="Грубость",
                   violator=away, quote=dict(description=desc))
        self.card["violations"] = [pen, dict(pen, violator=home, quote=None)]

        def read():
            return self.read(row=row)["pens"]

        for _ in range(2):
            self.assertEqual([(p["time"], p["side"], p["min"]) for p in read()], [("05:56", 0, 2), ("05:56", 1, 4)])
            self.assertEqual(read()[1]["reason"], "Атака вратаря (2 мин) + Грубость (2 мин)")
            self.assertEqual(pen["penalty_time"], 2)
            self.assertEqual(mobile.khl_penalties.violations(self.card)[0]["penalty_time"], 2)
        with patch.dict(stat, val=2):
            self.assertEqual(read()[1]["min"], 2)
        with patch.dict(self.card["text_events"][0], text="Статистика 1-го периода: Штраф: 2-2"):
            self.assertEqual(read()[1]["min"], 2)
        with patch.dict(pen, quote=dict(description=desc.replace("Динамо М", "Барыс"))):
            self.assertEqual(read()[1]["min"], 2)
        self.card["violations"].append(dict(pen, penalty_reason="Атака вратаря"))
        self.assertEqual([p["min"] for p in read()], [2, 2, 2])
        self.assertNotIn("penaltyBalance", self.read(row=row))

    def test_minutes_next_to_bench_minor_and_unknown_clock(self):
        # 34:27, СКА — Драконы. Командная запись не содержит violator.
        player = dict(team_id=44, name="Науменков Михаил", shirt_number=38)
        self.card["team_b"].update(pim=6, players=[dict(player, match_stats=[dict(id="pim", val=4)])])
        reason = "Игра высоко поднятой клюшкой"
        desc = f"Удаление. Науменков Михаил (СКА). 4 мин. {reason}."
        pen = dict(time=2067, period=2, penalty_time=2, penalty_reason=reason,
                   violator=player, quote=dict(description=desc))
        self.card["violations"] = [pen, dict(time=1579, period=2, violator=None, penalty_time=2,
                                            penalty_reason="Нарушение численного состава")]
        self.card["text_events"] = [dict(type="violation", seconds=1579,
                                        text="Командный штраф (СКА). Нарушение численного состава"),
                                    *[dict(text=f"Статистика {n}-го периода: Штраф: {s}")
                                      for n, s in enumerate(["0-0", "0-6", "0-0"], 1)]]
        self.card["team_a"]["pim"] = 0
        self.assertEqual([p["min"] for p in self.read()["pens"]], [2, 4])
        # Как на 31:48 у «Ак Барса», ещё 2 минуты подтверждены без второй метки времени.
        pen["quote"]["description"] = desc.replace("4 мин.", "2 мин.")
        r = self.read()
        self.assertEqual([p["min"] for p in r["pens"]], [2, 2])
        self.assertEqual(r["penaltyBalance"], [dict(side=1, period=2, num=38, who="Михаил Науменков", min=2)])
        with patch.dict(self.card, game_state_key="in_progress", period=2):
            self.assertNotIn("penaltyBalance", self.read())
        self.card["violations"].append(dict(pen, time=2112))
        self.assertNotIn("penaltyBalance", self.read())

    def test_mhl_two_reasons(self):
        self.card = game("mhl", MHL)
        self.schedule = [dict(event=self.card)]
        player = dict(team_id=42, name="Грошев Даниил", shirt_number=12)
        self.card["team_a"].update(pim=4, players=[dict(player, match_stats=[dict(id="pim", val=4)])])
        self.card["team_b"]["pim"] = 0
        self.card["text_events"] = [dict(text=f"Статистика {n}-го периода: Штраф: {s}")
                                    for n, s in enumerate(["0-0", "0-0", "4-0"], 1)]
        for reason, text, other in [
                ("Грубость", "2 мин. Грубость и 2 мин. Блокировка.", "Блокировка"),
                ("Оскорбление судей и неспортивное поведение", ". 2 мин. Толчок клюшкой.", "Толчок клюшкой")]:
            self.card["text_events"].append(dict(type="violation", seconds=3435,
                                                 text=f"Удаление. 12.Грошев Даниил (Локо). 2 мин. {reason}."))
            desc = "Удаление. Грошев Даниил (Локо)" + ("" if text.startswith(".") else " ") + text
            self.card["violations"] = [dict(time=3435, period=3, penalty_time=2, violator=player,
                                            penalty_reason=reason, quote=dict(description=desc))]
            r = self.read("mhl", MHL)
            self.assertEqual(r["pens"][0]["min"], 4)
            self.assertIn(other, r["pens"][0]["reason"])
            self.assertIn(reason, r["pens"][0]["reason"])
            self.assertFalse(r.get("partial"))

    def setUp(self):
        self.guard = patch.object(mobile, "_DAYS", mobile.OrderedDict())
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.card = game("khl", ROW)
        self.schedule = [dict(event=game("khl", ROW))]
        self.get = Mock(side_effect=self.fake_get)

    def fake_get(self, url):
        if "/events_v2.json?" in url:
            return json.dumps(self.schedule)
        if "/event_v2.json?id=" in url:
            return json.dumps(dict(event=self.card))
        raise AssertionError(url)

    def read(self, lg="khl", row=ROW, now=START+8000):
        return mobile.load(lg, row, now, self.get)

    def test_orientation_and_protocol(self):
        self.card["violations"] = [
            dict(time=2276, period=2, penalty_reason="Задержка игры", penalty_time=2,
                 violator={"team_id": 44, "name": "Петров Пётр", "shirt_number": 24}),
            dict(time=870, period=1, penalty_reason="Задержка игры", penalty_time=2, violator=None)]
        self.card["text_events"] = [dict(type="violation", seconds=870,
                                          text="Удаление. Командный штраф (Северсталь). 2 мин. Задержка игры.")]
        r = self.read()
        self.assertEqual([r["league"], r["home"], r["away"], r["time"]], ["КХЛ", "Северсталь", "СКА", "19:00"])
        self.assertEqual(r["logoUrls"][0], "https://img.khl.ru/teams/ru/1436/47/200.png")
        self.assertEqual(r["stats"]["sog"], [12, 5])
        self.assertEqual(r["goals"][0]["who"], "Иван Иванов")
        self.assertEqual(r["goals"][0]["assists"], ["Сергей Смирнов", "Пётр Петров"])
        self.assertEqual(r["goals"][0]["assistNums"], [3, 20])
        self.assertEqual([(p["time"], p["side"], p["who"]) for p in r["pens"]],
                         [("14:30", 0, "Командный штраф"), ("37:56", 1, "Пётр Петров")])
        self.card["text_events"] = []
        self.assertEqual(len(self.read()["pens"]), 1)
        self.assertEqual(self.read()["stats"]["pim"], [2, 2])

    def test_mhl_numbers_are_not_mobile_ids(self):
        self.card = game("mhl", MHL, 3023047)
        self.schedule = [dict(event=self.card)]
        r = self.read("mhl", MHL)
        self.assertEqual((r["league"], r["score"]), ("МХЛ", [1, 0]))
        self.assertTrue(r["source"].endswith("/mhl_mobile/event_v2.json?id=3023047"))
        self.card = dict(self.card, khl_id=903522)
        self.assertIsNone(self.read("mhl", MHL))
        self.assertIsNone(self.read("khl", MHL))

    def test_guard_teams_stage_date_and_both_ids(self):
        for bad in (dict(game_state_key="not_yet_started"), dict(start_at=(START+86400)*1000),
                    dict(team_b=team("Чужая команда", 44, 9)), dict(team_a=team("Северсталь", 44, 9)),
                    dict(id=999), dict(khl_id=999), dict(outer_stage_id=1440), dict(score="1:1")):
            self.card = dict(game("khl", ROW), **bad)
            self.assertIsNone(self.read(), bad)
        self.card = game("khl", ROW)
        self.assertIsNone(self.read(row=ROW[:5]+[902375]))
        self.assertIsNone(self.read(now=START-1))
        self.assertIsNone(self.read("vhl"))
        self.assertIsNone(self.read(row=ROW[:3]))

    def test_ambiguous_schedule_and_bad_reply(self):
        self.schedule.append(dict(event=game("khl", ROW, 999)))
        self.assertIsNone(self.read())
        for data in ("{}", "[]", "<!doctype html>", None):
            self.assertIsNone(mobile.load("khl", ROW, START, lambda _: data))
        self.assertIsNone(mobile.load("khl", ROW, START, Mock(side_effect=TimeoutError())))

    def test_mhl_double_minor(self):
        # Астана, 21.12. В мобильной ленте один штраф на 19:00, в протоколе два по 2.
        row = [DAY, "17:00", "Снежные Барсы", "Реактор", "Астана", 506]
        self.card = game("mhl", row)
        self.schedule = [dict(event=self.card)]
        self.card["team_a"]["pim"] = 0
        player = dict(team_id=44, name="Волобуев Семён", shirt_number=56, match_stats=[dict(id="pim", val=4)])
        self.card["team_b"].update(pim=4, players=[player])
        pen = dict(time=1140, period=1, penalty_time=2, violator=player, penalty_reason="Игра высоко поднятой клюшкой")
        self.card["violations"] = [pen]
        title = "<title>МХЛ. Игра номер 506 20 дек 2026: Снежные Барсы-Реактор (онлайн трансляция)</title>"
        item = ('<li class="b-text_translation_item"><span class="e-event_time">19:00</span>'
                '<p class="e-action_txt">Удаление. Реактор. &nbsp;<b>56. Волобуев Семён</b>. '
                '2 мин. Игра высоко поднятой клюшкой.</p></li>')

        def fetch(url):
            if url == "https://text.mhl.khl.ru/903521.html":
                if page is None:
                    raise TimeoutError()
                return page
            return self.fake_get(url)

        self.get.side_effect = fetch
        page = title + item * 2
        r = self.read("mhl", row)
        self.assertEqual([(p["time"], p["min"], p["num"]) for p in r["pens"]], [("19:00", 4, 56)])
        self.assertFalse(r.get("partial"))
        # МХК Спартак — Алмаз, 39:35. Один из двух малых штрафов отбывал партнёр.
        served = item.replace("</p>", " Отбывал: <b>19. Плесовских Александр</b></p>")
        page = title + item + served
        r = self.read("mhl", row)
        self.assertEqual([(p["min"], p["num"], p["who"]) for p in r["pens"]], [(4, 56, "Семён Волобуев")])
        self.assertFalse(r.get("partial"))
        for page in (None, title + item, title + item * 3, title.replace("506", "507") + item * 2,
                     title + served, title + item + served.replace("клюшкой.", "клюшкой. Отмена."),
                     title + item + served.replace("56.", "57."), title + item + served.replace("19:00", "19:01"),
                     title.replace("20 дек", "21 дек") + item * 2, title.replace("Реактор", "Локо") + item * 2,
                     title + item + item.replace("19:00", "19:01"), title + item + item.replace("56.", "57.")):
            r = self.read("mhl", row)
            self.assertTrue(r["partial"])
            self.assertEqual(r["pens"][0]["min"], 2)
        self.get.side_effect = self.fake_get  # при отсутствии личного подтверждения не запрашивать страницу
        player["match_stats"][0]["val"] = 2
        self.assertTrue(self.read("mhl", row)["partial"])
        player["match_stats"][0]["val"] = 4
        self.card["violations"] = [pen, pen]
        self.assertEqual([p["min"] for p in self.read("mhl", row)["pens"]], [2, 2])
        pen["penalty_time"] = 4
        self.card["violations"] = [pen]
        self.assertEqual([p["min"] for p in self.read("mhl", row)["pens"]], [4])

    def test_only_schedule_cached(self):
        self.card.update(game_state_key="in_progress", period=1, score="0:0", scores={"first_period":"0:0"},
                         goals=[], text_events=[dict(text="Статистика матча: Броски в створ: 3-2")])
        self.assertEqual(self.read(now=START)["periods"], [[0, 0]])
        self.card.update(score="1:0", goals=[goal(60, "1:0")], scores={"first_period":"1:0"})
        r = self.read(now=START+90)
        self.assertEqual((r["stage"], r["score"], r["live"]), ("1", [1, 0], True))
        self.assertEqual(r["stats"]["sog"], [12, 5])
        self.assertEqual(self.get.call_count, 3)
        self.read(now=START+1801)
        self.assertEqual(self.get.call_count, 5)

    def test_live_period_break_and_final(self):
        self.card.update(game_state_key="in_progress", period=2, goals=[goal(1630, "1:1", False, 2), goal(60, "1:0")],
                         score="1:1", scores={"first_period":"1:0", "second_period":"0:1", "third_period":"0:0"})
        r = self.read()
        self.assertEqual((r["stage"], r["periods"]), ("2", [[1, 0], [0, 1]]))
        self.assertEqual(r["goals"][1]["side"], 1)
        self.card["scores"].pop("third_period")
        self.card["period"] = 10
        self.assertEqual(self.read()["stage"], "П")
        self.card["scores"].update(third_period="0:0", overtime="0:0")
        self.card["period"] = 4
        self.assertEqual(self.read()["stage"], "ОТ")
        self.card.update(game_state_key="finished", period=-1, score="2:1")
        self.card["scores"]["overtime"] = "1:0"
        self.card["goals"].insert(0, goal(3715, "2:1", True, 4))
        r = self.read()
        self.assertFalse(r["live"])
        self.assertEqual((r["stage"], r["extra"], r["goals"][-1]["time"]), ("", "ОТ", "61:55"))

    def test_in_game_penalty_shot(self):
        # КХЛ 3001699, МХЛ 3023183. В обоих протоколах статус есть, сокращение пустое.
        for lg, row, second in (("khl", ROW, 3387), ("mhl", MHL, 3040)):
            with self.subTest(league=lg):
                self.card = game(lg, row)
                self.schedule = [dict(event=self.card)]
                shot = dict(goal(second, "0:1", False, 3), status="Штрафной бросок",
                            status_abbr=None, assistants=[])
                self.card.update(score="0:1", goals=[shot], game_state_key="in_progress", period=3,
                                 scores=dict(first_period="0:0", second_period="0:0", third_period="0:1"),
                                 violations=[dict(time=second, period=3, penalty_time=0, penalty_reason="Бросок клюшки")])
                for t in ("team_a", "team_b"):
                    self.card[t]["pim"] = 0
                self.get.reset_mock()
                r = self.read(lg, row)
                self.assertEqual(self.get.call_count, 2)  # календарь и одна карточка
                self.assertTrue(r["goals"][0]["penaltyShot"])
                self.assertEqual((r["goals"][0]["strength"], r["stats"]["goals"], r["pens"]), ("", [0, 1], []))
                self.assertNotIn("pp", r["periodStats"][2])
                shot.update(status_abbr="шб")
                self.card.update(game_state_key="finished", period=-1)
                self.assertTrue(self.read(lg, row)["goals"][0]["penaltyShot"])
                shot.update(status="В равенстве", status_abbr=None)
                self.assertNotIn("penaltyShot", self.read(lg, row)["goals"][0])

    def test_shootout_score_is_separate(self):
        self.card.update(game_state_key="in_progress", period=5, score="1:1",
                         scores=dict(first_period="1:1", second_period="0:0", third_period="0:0", overtime="0:0"),
                         goals=[goal(740, "1:1", False), goal(60, "1:0")])
        self.assertEqual(self.read()["stage"], "Б")
        self.card.update(game_state_key="finished", period=-1, score="1:2")
        self.card["scores"]["bullitt"] = "1:3"
        self.card["goals"].insert(0, dict(goal(3900, "1:2", False, None), status_abbr="шб"))
        r = self.read()
        self.assertEqual((r["extra"], r["shootout"], r["score"]), ("Б", [1, 3], [1, 2]))
        self.assertEqual(r["stats"]["goals"], [1, 1])
        self.assertEqual((len(r["goals"]), len(r["periods"])), (2, 4))
        self.card["goals"][0].update(status="Буллит", status_abbr="ШБ")
        self.assertEqual(self.read()["goals"], r["goals"])
        self.card["goals"][0].update(period=5, status="Штрафной бросок")
        self.assertEqual(self.read()["goals"], r["goals"])

    def test_mhl_final_shot_correction(self):
        # В итоговой разбивке 23.12 у гостей добавлен один бросок в створ.
        row = ["2026-12-23", "18:30", "МХК Спартак МАХ", "Красная машина Юниор", "Москва", 516]
        self.card = dict(game("mhl", row, 3023099), khl_id=903534, start_at=1798039800000,
                         score="5:0", scores=dict(first_period="2:0", second_period="2:0", third_period="1:0"),
                         goals=[goal(t, f"{i}:0", p=t//1200+1) for i, t in enumerate((322, 520, 1505, 1612, 3167), 1)])
        self.card["team_a"].update(shots_all=49, shots=26, pim=0)
        self.card["team_b"].update(shots_all=64, shots=31, pim=0)
        self.schedule = [dict(event=self.card)]
        title = "<title>Игра номер 516 23 дек 2026: МХК Спартак МАХ-Красная машина Юниор (онлайн трансляция)</title>"
        lines = ["Броски: 12-18 ; Броски в створ: 8-5 ; Голы: 2-0",
                 "Броски: 20-24 ; Броски в створ: 10-14 ; Голы: 2-0",
                 "Броски: 17-22 ; Броски в створ: 8-12 ; Голы: 1-0"]
        blocks = [f'<div class="game-legend-item-text-block"><p><strong>Статистика {i} периода:</strong>'
                  f' {line}</p></div>' for i, line in enumerate(lines, 1)]
        page = title + "".join(blocks)
        lines[1] = lines[1].replace("20-24", "20-23").replace("10-14", "10-13")
        self.card["text_events"] = [dict(text=f"Статистика {i}-го периода: {s}") for i, s in enumerate(lines, 1)]

        def read(body):
            def fetch(url):
                if url != "https://text.mhl.khl.ru/903534.html":
                    return self.fake_get(url)
                if body is None:
                    raise TimeoutError()
                return body
            self.get.side_effect = fetch
            return self.read("mhl", row, 1798058000)["periodStats"]

        self.assertEqual([p["shots"] for p in read(page)], [[12, 18], [20, 24], [17, 22]])
        self.assertEqual([p["sog"] for p in read(page)], [[8, 5], [10, 14], [8, 12]])
        for bad in (None, page.replace("516", "517"), page.replace("10-14", "10-13"),
                    page.replace("2-0", "1-1"), page + blocks[1], title + blocks[0]):
            self.assertTrue(all("sog" not in p and "shots" not in p for p in read(bad)))

    def test_avoid_conflicting_statistics(self):
        self.card["text_events"] = [dict(text="Статистика матча: Голы: 1-0 ; Время в атаке: 09:32-05:23")]
        for i in range(1, 4):
            self.card["text_events"].append(dict(text=f"Статистика {i}-го периода: Броски в створ: 4-2 ; Вбрасывания: 2-2"))
        r = self.read()
        self.assertEqual(r["stats"]["attack"], [572, 323])
        self.assertEqual(r["stats"]["sog"], [12, 5])
        self.assertTrue(all(v.get("fo") == [2, 2] and "sog" not in v for v in r["periodStats"]))

    def test_live_current_stats_only_with_confirmed_previous_values(self):
        self.card.update(game_state_key="in_progress", period=2,
                         text_events=[dict(text="Статистика 1-го периода: Броски в створ: 7-4 ; Вбрасывания: 7-4")])
        r = self.read()
        self.assertEqual(r["periodStats"][1]["sog"], [5, 1])
        self.assertNotIn("fo", r["periodStats"][1])  # Противоречивый итог, отрицательные значения запрещены.
        self.assertNotIn("pim", r["periodStats"][1])  # Нет данных за первый период.
        self.card.update(scores={}, goals=[], score="0:0")
        r = self.read()
        self.assertEqual(r["periods"], [[0, 0], [0, 0]])

    def test_cancelled_goal_or_wrong_author(self):
        self.card["goals"].append(goal(79, "2:0"))
        self.assertFalse(self.read()["goals"])
        self.card["goals"] = [goal(90, "1:0", False)]
        self.assertFalse(self.read()["goals"])
        self.card["goals"] = [dict(goal(60, "1:0"), author=None, assistants=[])]
        self.assertEqual(self.read()["goals"][0]["who"], "")


if __name__ == "__main__":
    unittest.main()
