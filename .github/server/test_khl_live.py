"""Проверка протокола КХЛ без сети, бота, секретов и записи файлов."""
import unittest
from unittest.mock import patch

import khl_live as live


DAY = "2026-12-16"
GAME = dict(o="Ак Барс", home=False, kickoff=1797438600)


def goal(t=210, score="1:0", team=40, period=1, name="Галимов Артём"):
    return dict(time=t, period=period, score=score, status_abbr="рав",
                author=dict(team_id=team, name=name), assistants=[])


def event(**fields):
    e = dict(id=3001587, khl_id=902357, outer_stage_id=1436, start_at=1797438600000,
             team_a=dict(id=40, khl_id=53, name="Ак Барс"),
             team_b=dict(id=32, khl_id=38, name="Салават Юлаев"),
             game_state_key="in_progress", period=1, score="1:0", goals=[goal()])
    return {"event": dict(e, **fields)}


def parse(**fields):
    return live.parse(event(**fields), DAY, GAME)


class KhlLive(unittest.TestCase):
    def setUp(self):
        live._schedule.cache_clear()
        self.addCleanup(live._schedule.cache_clear)
        url = patch.object(live.urllib.request, "urlopen", side_effect=AssertionError("Сеть отключена"))
        url.start()
        self.addCleanup(url.stop)

    def test_cache_keeps_only_confirmed_id_and_not_live_data(self):
        new = event(score="1:1", goals=[goal(), goal(379, "1:1", 32, name="Алалыкин Данил")])
        replies = [[], [event(), event()], [event()], event(), new, event(id=1), event(khl_id=2), OSError()]
        with patch.object(live, "_get", side_effect=replies) as get:
            self.assertIsNone(live.read(DAY, GAME))
            self.assertIsNone(live.read(DAY, GAME))
            self.assertEqual(live.read(DAY, GAME)["a"], 0)
            self.assertEqual(live.read(DAY, GAME)["a"], 1)
            for _ in range(3):
                self.assertIsNone(live.read(DAY, GAME))
            self.assertEqual(sum(c.args[0].startswith("events_v2") for c in get.call_args_list), 3)

    def test_game_identity(self):
        for g in (dict(GAME, home=True), dict(GAME, o="Амур"), dict(GAME, kickoff=1797438601)):
            self.assertIsNone(live.parse(event(), DAY, g))
        self.assertIsNone(live.parse(event(), "2026-12-17", GAME))
        self.assertIsNone(parse(game_state_key="not_yet_started"))
        self.assertIsNone(parse(team_b=dict(id=32, khl_id=99, name="Салават Юлаев")))

    def test_no_provisional_or_permuted_scores(self):
        # Не позволяем ни 00:00, ни шагу 1:0 → 0:2 переупорядочить прежние события.
        for rows in ([goal(0)], [dict(goal(), author=None)], [goal(team=32)],
                     [goal(1005, period=2)], [goal(), goal()], [], [goal(score="2:0")],
                     [goal(600), goal(500, "2:0")], [goal(), goal(550, "0:2")]):
            with self.subTest(rows=rows):
                self.assertIsNone(parse(period=2, goals=rows, score=rows[-1]["score"] if rows else "1:0"))
        self.assertIsNone(parse(game_state_key="finished", score="0:0", goals=[]))

    def test_side_for_goal_and_penalty_comes_from_team(self):
        second = goal(379, "1:1", 32, name="Алалыкин Данил")
        second["assistants"] = [dict(name="Маджио Мэттью"), dict(name="Кузнецов Максим Н.")]
        away = dict(time=2180, period=2, penalty_time=2, penalty_reason="Подножка",
                    violator=dict(team_id=32, name="Жаровский Александр"))
        home = dict(away, violator=dict(team_id=40, name="Галимов Артём"))
        result = parse(period=2, score="1:1", goals=[second, goal()],
                       violations=[away, home, home, dict(home, penalty_time=0)])
        first, equalizer = result["goals"]
        self.assertEqual((first["us"], first["them"], first["who"]), (0, 1, "Артём Галимов"))
        self.assertEqual(equalizer["a"], ["Мэттью Маджио", "Максим Кузнецов"])
        self.assertEqual([(x["mine"], x["min"]) for x in result["pens"]], [(True, 2), (False, 2)])

    def test_two_minors_keep_one_live_event_and_its_delivery_key(self):
        team = event()["event"]["team_b"]
        who = dict(team_id=team["id"], name="Игрок Иван", shirt_number=9)
        team.update(pim=4, players=[dict(who, match_stats=[dict(id="pim", val=4)])])
        pen = dict(time=2039, period=2, penalty_time=2, penalty_reason="Грубость", violator=who)
        before = parse(period=2, team_b=team, violations=[pen])["pens"]
        pen["quote"] = dict(description="Удаление. Игрок Иван (Салават Юлаев). 2 мин. Грубость. 2 мин. Подножка.")
        after = parse(period=2, team_b=team, violations=[pen])["pens"]
        self.assertEqual(after, [dict(before[0], min=4, why="Грубость (2 мин) + Подножка (2 мин)")])
        self.assertEqual(pen["penalty_time"], 2)

    def test_period_snapshots_are_running_totals_in_club_order(self):
        lines = [{"text": line} for line in (
            "Статистика после 2-х периодов: Броски в створ: 20-24 ; Штраф: 7-9",
            "Статистика 2-го периода: Броски в створ: 10-10 ; Штраф: 2-4",
            "Статистика 1-го периода: Броски в створ: 10-14 ; Штраф: 5-5")]
        second = parse(period=10, text_events=lines)
        self.assertEqual((second["code"], second["period"]), ("break_second", 2))
        self.assertEqual(second["snapshots"]["1"]["sog"], [14, 10])
        self.assertEqual(second["stats"]["sog"], [24, 20])
        self.assertEqual(parse(period=10, text_events=lines[1:])["stats"], second["stats"])
        self.assertIsNone(parse(period=3, text_events=lines)["stats"])
        lines.insert(0, {"text": "Статистика матча: Броски в створ: 32-34 ; Штраф: 15-31"})
        final = parse(game_state_key="finished", period=-1, goals=[dict(goal(), status_abbr="бол")],
                      text_events=lines)
        self.assertEqual(final["stats"], {"sog": [34, 32], "pim": [31, 15], "pp": [0, 1]})
        self.assertEqual(final["stats"], final["snapshots"]["3"])

    def test_regulation_summary_does_not_replace_overtime_totals(self):
        lines = [{"text": line} for line in (
            "Статистика овертайма: Броски в створ: 2-1",
            "Начало овертайма",
            "Статистика матча: Броски в створ: 18-23",
            "Начало 3 периода",
            "Статистика матча: Броски в створ: 12-17")]
        result = parse(game_state_key="finished", period=-1, goals=[goal(3704, period=4)],
                       text_events=lines)
        self.assertEqual(result["snapshots"]["2"]["sog"], [17, 12])
        self.assertEqual(result["snapshots"]["3"]["sog"], [23, 18])
        self.assertEqual(result["stats"]["sog"], [24, 20])

    def test_overtime_and_shootout(self):
        winner = goal(3704, period=4)
        ot = parse(period=-1, game_state_key="finished", goals=[winner], scores={"overtime": "1:0"})
        self.assertEqual((ot["period"], ot["code"], ot["x"]), (4, "finished", "ОТ"))
        self.assertIsNone(parse(period=-1, game_state_key="finished", score="2:0",
                                goals=[goal(), dict(winner, score="2:0")]))
        deciding = dict(winner, time=3900, period=None, status_abbr="шб")
        so = parse(period=-1, game_state_key="finished", goals=[deciding], scores={"bullitt": "3:1"})
        self.assertEqual((so["period"], so["x"], so["a"], so["h"]), (5, "Б", 0, 1))
        self.assertEqual(len(so["goals"]), 1)
        self.assertIsNone(parse(period=-1, game_state_key="finished", score="2:0",
                                goals=[goal(), dict(deciding, score="2:0")]))


if __name__ == "__main__":
    unittest.main()
