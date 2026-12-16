"""Проверки двух официальных источников без сети и данных бота."""
import copy
import json
import unittest
from unittest.mock import patch

import lineup_khl as khl


DAY = "2026-12-06"
GAME = dict(o="Северсталь", home=True, kickoff=1796556600)
# Группы матча 902348. Сокращённая разметка, тестовые ID и номера.
NAMES = ["Вязовой Семён", "Бочаров Иван", "Алексеев Александр", "Зоркин Никита",
         "Кулик Евгений", "Цулыгин Ярослав", "Стюарт Дин", "Варлов Сергей",
         "Комаров Александр С.", "Педан Руслан", "Алалыкин Данил", "Сучков Егор", "Шипачёв Вадим",
         "Родуолд Джек", "Броссо Девин", "Маджио Мэттью", "Загребин Максим", "Шайхлисламов Алан",
         "Жаровский Александр", "Горшков Артём", "Ефремов Владислав", "Кузнецов Максим Н."]
ROLES = ["goaltender"] * 2 + ["defensemen"] * 8 + ["forward"] * 12
RU = ["Вратарь"] * 2 + ["Защитник"] * 8 + ["Нападающий"] * 12


def page(home=True):
    teams = [("Салават Юлаев", True), ("Северсталь", False)]
    side = "left" if home else "right"
    text = ('<p class="poster__title">06 декабря 2026</p><p class="poster__title">14:30</p>'
            '<div data-content="roster">')
    for n, title in enumerate(("Первые", "Вторые", "Третьи", "Четвёртые")):
        text += (f'<h4 class="match-center__teams-after-title">{title} пятерки</h4>'
                 '<article class="match-center__teams-after">')
        group = ([0] if n == 0 else []) + [2 + 2*n, 3 + 2*n, 10 + 3*n, 11 + 3*n, 12 + 3*n]
        for i in group:
            prefix = "match-center__teams-after-content-" + side + "-item"
            text += (f'<div class="{prefix}"><span class="{prefix}-info-number-value">{i+1}</span>'
                     f'<a href="/players/{i+1}/">{NAMES[i]}</a>'
                     f'<span class="{prefix}-info-role">{RU[i]}</span></div>')
        text += "</article>"
    text += '<a href="/pdf/1436/902348/game-902348-start-ru.pdf">PDF</a>'
    for club, ours in teams if home else reversed(teams):
        text += ('<div class="match-center__teams-column">'
                 f'<h4 class="match-center__teams-club-name">{club}</h4>')
        if ours:
            for i, name in enumerate(NAMES):
                text += ('<article class="match-center__teams-player">'
                         f'<a href="/players/{i+1}/">{name}</a>'
                         f'<span class="match-center__teams-player-position">{RU[i]} | №{i+1}</span></article>')
        text += "</div>"
    return text.replace("Шипачёв Вадим", "Шипачёв Вади́м (К)")


class KhlLineup(unittest.TestCase):
    def setUp(self):
        squad = [dict(khl_id=i+1, shirt_number=i+1, name=name, role_key=ROLES[i]) for i, name in enumerate(NAMES)]
        self.team = dict(khl_id=38, name="Салават Юлаев", players=squad,
                         start_fives=[squad[i] for i in [0, 2, 3, 10, 11, 12]])
        self.schedule = dict(id=3001551, khl_id=902348, outer_stage_id=1436, start_at=GAME["kickoff"] * 1000,
                             team_a=dict(khl_id=38, name="Салават Юлаев"),
                             team_b=dict(khl_id=56, name="Северсталь"))
        self.event = dict(copy.deepcopy(self.schedule), team_a=self.team)
        self.text = page()
        self.offline = set()

    def fetch(self, url):
        if any(key in url for key in self.offline):
            raise TimeoutError()
        if "events_v2" in url:
            return json.dumps([dict(event=self.schedule)])
        if url == khl._MOBILE + "event_v2.json?id=3001551":
            return json.dumps(dict(event=self.event))
        if url == khl._KHL + "/calendar/":
            return ('<span class="calendar__date" data-date="12-06"></span><li class="calendar__card match-card">'
                    '<a href="/game/1436/902348/protocol/"></a><span class="match-card__name">Салават Юлаев</span>'
                    '<span class="match-card__name">Северсталь</span></li>')
        self.assertEqual(url, khl._KHL + "/game/1436/902348/text/")
        return self.text

    def read(self, **changes):
        with patch.object(khl, "_get", self.fetch):
            return khl.read(None, DAY, dict(GAME, **changes))

    def test_combined(self):
        out = self.read()
        self.assertEqual(out["src"], "khl")
        self.assertEqual(len(out["roster"]), 22)
        self.assertIn("Александр Комаров", out["roster"])
        self.assertEqual(len(out["starters"]), 6)
        self.assertEqual(out["units"]["g"], ["Семён Вязовой", "Иван Бочаров"])
        self.assertEqual(out["units"]["f"][0], ["Данил Алалыкин", "Егор Сучков", "Вадим Шипачёв"])
        self.assertNotIn("f", out)

    def test_away_side(self):
        for row in [self.schedule, self.event]:
            row["team_b"], row["team_a"] = row["team_a"], row["team_b"]
        self.text = page(False)
        self.assertEqual(len(self.read(home=False)["units"]["d"]), 4)
        self.assertIsNone(self.read())

    def test_independent_sources(self):
        self.offline = {"webcaster"}
        self.assertEqual(len(self.read()["units"]["f"]), 4)
        self.offline = {"www.khl.ru"}
        result = self.read()
        self.assertEqual(len(result["starters"]), 6)
        self.assertNotIn("units", result)
        self.offline.add("webcaster")
        self.assertIsNone(self.read())

    def test_no_list_before_match(self):
        self.text = '<h1>Составы команд</h1>'
        self.team.update(players=[], start_fives=[])
        self.assertIsNone(self.read())

    def test_match_identity(self):
        for bad in [dict(o="Ак Барс"), dict(home=False), dict(kickoff=GAME["kickoff"]+1800),
                    dict(kickoff=GAME["kickoff"]+86400)]:
            self.assertIsNone(self.read(**bad))
        self.offline = {"www.khl.ru"}
        for field in ("id", "khl_id", "start_at", "outer_stage_id"):
            self.event[field] += 1
            self.assertIsNone(self.read())
            self.event[field] -= 1
        self.team["khl_id"] = 53
        self.assertIsNone(self.read())

    def test_text_wrong_date_or_game(self):
        self.offline = {"webcaster"}
        for old in ["06 декабря 2026", "14:30", "game-902348-start-ru", "Северсталь"]:
            self.text = page().replace(old, "другое")
            self.assertIsNone(self.read())

    def test_conflicts_do_not_invent_units_or_starters(self):
        self.team["start_fives"][0] = self.team["players"][2]
        self.text = self.text.replace("Броссо Девин", "Набиев Артем")
        out = self.read()
        self.assertEqual(out["starters"], [])
        self.assertIn("Девин Броссо", out["roster"])
        self.assertNotIn("units", out)

    def test_invalid_roster(self):
        self.offline = {"www.khl.ru"}
        self.team["players"][0] = self.team["players"][1]
        self.assertIsNone(self.read())

    def test_bad_group_does_not_destroy_roster(self):
        self.text = self.text.replace("Четвёртые пятерки", "Первые пятерки")
        self.assertNotIn("units", self.read())


if __name__ == "__main__":
    unittest.main()
