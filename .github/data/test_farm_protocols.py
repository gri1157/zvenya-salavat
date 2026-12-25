"""Данные официальных таблиц в сокращённом виде. Без сети и вызова бота."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import farm_protocols as farm


class Protocols(unittest.TestCase):
    def test_batch_keeps_both_protocols_and_recovers_missing_day(self):
        # Две даты одного соперника. Общий список заменяет только поиск номеров.
        days = ["2026-12-06", "2026-12-08"]
        rows = [[d, "17:00", "Салават Юлаев", "Северсталь", "Уфа", 902348+i] for i,d in enumerate(days)]
        events = []
        for i, row in enumerate(rows):
            player = dict(name="Вязовой Семён", match_stats=[dict(id="toi", val=60)])
            events.append(dict(event=dict(start_at=int(datetime.fromisoformat(row[0]+"T17:00:00+03:00").timestamp())*1000,
                id=3001551+i, khl_id=row[5], outer_stage_id=1436, game_state_key="finished",
                team_a=dict(id=32, name=row[2], players=[player]), team_b=dict(id=42, name=row[3]))))
        full = farm.ds.mobile_url("khl", *days)
        def get(url):
            calls.append(url)
            if url == full:
                return json.dumps(combined)
            for day, item in zip(days, events):
                if url == farm.ds.mobile_url("khl", day):
                    return json.dumps([item])
                if url.endswith("event_v2.json?id=%d" % item["event"]["id"]):
                    return json.dumps(item)
            self.fail(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(farm, "SERVER", Path(tmp)):
            Path(tmp, "season.json").write_text(json.dumps({"khl": rows}))
            Path(tmp, "vhl_scoreboard.json").write_text("{}")
            for combined, count in [(events, 3), (events[:1], 4), (events*8, 5)]:
                calls = []
                with patch.object(farm.day_mobile, "_DAYS", farm.day_mobile.OrderedDict()):
                    self.assertEqual(farm.collect("sal", "2026-12-09", get), {"семен вязовой": 2})
                self.assertEqual(len(calls), count)
                self.assertEqual(len(set(calls)), count)
        other = [["2026-12-07"]] * 13
        self.assertEqual(len(list(farm.batches(rows + other, rows))), 1)
        self.assertEqual(len(list(farm.batches(rows + other + other[:1], rows))), 2)

    def test_vhl(self):
        row = ["2026-12-20", "", "Торос", "ЦСК ВВС", "Нефтекамск", 496]
        page = """
        <strong class="match-card__team-name">Торос</strong><strong class="match-card__team-name">ЦСК ВВС</strong>
        <p class="match-card__number">№496</p><time class="match-card__date">20 Декабрь 2026</time>
        <h3>Статистика игроков</h3><h4 class="table-wrap__team-name">Торос</h4>
        <table><tr><th></th><th>Игрок</th><th>И</th><th>Ш</th><th>А</th><th>О</th><th>ВП/И</th></tr>
        <tr><td>79</td><td>Набиев Артём (А)</td><td>1</td><td>0</td><td>0</td><td>0</td><td>13:46</td></tr>
        </table><h4 class="table-wrap__team-name">ЦСК ВВС</h4>"""
        self.assertEqual(farm.vhl(page, row), {"артем набиев": [0, 0, "13:46"]})
        for bad in (page.replace("№496", "№495"), page.replace("20 Дек", "19 Дек"),
                    page.replace("13:46", "13:60"), page.replace("ЦСК ВВС", "Звезда"), page.replace("<td>0", "<td>1")):
            with self.assertRaises(ValueError):
                farm.vhl(bad, row)

    def test_second_goalie(self):
        def goalie(n, minutes):
            return dict(name=n, role_key="goaltender", match_stats=[dict(id="toi", val=minutes)])
        players = [goalie("Вязовой Семён", 46.55), goalie("Елин Илья", 13.45), goalie("Бай Егор", 0)]
        event = dict(game_state_key="finished", team_a=dict(name="Барыс"),
                     team_b=dict(name="Салават Юлаев", players=players))
        self.assertEqual(farm.participants(event), {"семен вязовой", "илья елин"})
        with self.assertRaises(ValueError):
            farm.participants(dict(event, game_state_key="live"))
        players.append(players[1])
        with self.assertRaises(ValueError):
            farm.participants(event)

    def test_mhl(self):
        def player(n, role="forward", minutes=12.5):
            return dict(name=n, role_key=role, match_stats=[dict(id="toi", val=minutes)])
        players = [player("Ранерт Александр"), player("Заец Даниил"), player("Макаркин Артём"),
                   player("Ткачёв Кирилл", "goaltender", 0)]
        goal = dict(period=1, author=dict(name=players[0]["name"], team_id=10), assistants=players[1:3])
        event = dict(game_state_key="finished", team_a=dict(name="Алмаз"),
                     team_b=dict(name="Толпар", id=10, players=players),
                     goals=[goal, dict(goal, period=5), dict(goal, author=dict(team_id=11))])
        self.assertEqual(farm.mhl(event), {"александр ранерт": [1, 0, "12:30"],
                                         "даниил заец": [0, 1, "12:30"], "артем макаркин": [0, 1, "12:30"]})

    def test_personal_last(self):
        last = ("2026-12-20", "ЦСК ВВС", {"игрок": [0, 0, "13:46"]})
        prior = ("2026-12-09", "Звезда", {"игрок": [0, 1, "14:12"], "другой": [1, 0, "12:34"]})
        rows = farm.totals([last, prior])
        self.assertEqual(rows["игрок"], [2, 0, 1, "2026-12-20", "ЦСК ВВС", 0, 0, "13:46"])
        self.assertEqual(rows["другой"][3], "2026-12-09")
        with self.assertRaises(ValueError):
            farm.totals([last, last])


if __name__ == "__main__":
    unittest.main()
