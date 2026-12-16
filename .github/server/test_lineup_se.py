"""Проверка заявок СЭ без обращений в сеть и без записей в хранилища."""
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import lineup_se

DATA = tempfile.TemporaryDirectory()
with patch.dict(os.environ, ZV_DATA=DATA.name, BOT_TOKEN=""):
    import api


DAY = "2026-11-12"
# Поля composition.personsByRole со страницы /hockey/L/matchcenter/129350/.
# В исходнике имена и фамилии раздельно, игроки отсортированы по игровому номеру.
PLAYERS = {
    "trainer": [(374, None, "Виктор Козлов")],
    "goalkeeper": [(15683, 35, "Семен Вязовой"), (6518, 60, "Иван Бочаров")],
    "defender": [(14827, 8, "Александр Комаров"), (5541, 43, "Евгений Кулик"),
                 (4186, 49, "Ефим Гуркин"), (11611, 52, "Никита Зоркин"),
                 (10514, 53, "Руслан Педан"), (15625, 73, "Ярослав Цулыгин"),
                 (4215, 88, "Артем Земченок")],
    "forward": [(11823, 21, "Джек Родуолд"), (16695, 37, "Максим Загребин"),
                (12964, 56, "Шелдон Ремпал"), (15651, 57, "Девин Броссо"),
                (13504, 61, "Данил Алалыкин"), (6521, 65, "Владислав Ефремов"),
                (14123, 71, "Максим Кузнецов"), (17326, 77, "Артур Фаизов"),
                (6513, 78, "Денис Орлович-Грудков"), (16697, 79, "Артем Набиев"),
                (17857, 81, "Мэттью Маджо"), (2762, 87, "Вадим Шипачев"),
                (17162, 97, "Александр Жаровский")],
}


class MatchLineup(unittest.TestCase):
    def setUp(self):
        self.game = dict(o="Ак Барс", home=True, kickoff=1794492000)
        teams = dict(homeTeam=dict(id=8, name="Салават Юлаев"), guestTeam=dict(id=9, name="Ак Барс"))
        self.match = dict(teams, id=129350, date=DAY + "T17:00:00.000Z", status={"code": "finished"})
        self.rows = []
        for role, players in PLAYERS.items():
            group = [dict(id=pid, number=num, firstName=name.split()[0], lastName=name.split()[1])
                     for pid, num, name in players]
            self.rows.append(dict(role=role, homePersons=group, guestPersons=[]))
        self.comp = dict(teams, personsByRole=self.rows)
        self.source = SimpleNamespace(SE=api.SE, se_match_id=Mock(return_value="129350"),
                                      fetch=Mock(), se_obj=api.se_obj)

    def read(self):
        self.source.fetch.return_value = json.dumps(dict(match=self.match, composition=self.comp),
                                                    ensure_ascii=False, separators=(",", ":"))
        return lineup_se.read(self.source, DAY, self.game)

    def test_full_list_without_coach_or_invented_lines(self):
        result = self.read()
        self.assertEqual(result, {"src": "se", "roster": [name for role, group in PLAYERS.items()
                                                        if role != "trainer" for _, _, name in group]})
        self.source.se_match_id.assert_called_once_with(DAY, "Ак Барс")
        self.source.fetch.assert_called_once_with(api.SE + "/hockey/L/matchcenter/129350/")

    def test_only_our_side_for_away_game(self):
        self.game["home"] = False
        self.assertIsNone(self.read())
        for obj in (self.match, self.comp):
            obj["homeTeam"], obj["guestTeam"] = obj["guestTeam"], obj["homeTeam"]
        self.assertIsNone(self.read())
        for row in self.rows:
            row["guestPersons"], row["homePersons"] = row["homePersons"], row["guestPersons"]
        self.assertEqual(len(self.read()["roster"]), 22)

    def test_reject_other_games_and_cancelled(self):
        for key, value in (("date", "2026-12-01T19:00:00.000Z"), ("id", 129422),
                           ("status", {"code": "postponed"}), ("guestTeam", dict(id=10, name="Амур"))):
            with self.subTest(key=key):
                original = self.match[key]
                self.match[key] = value
                self.assertIsNone(self.read())
                self.match[key] = original
        self.comp["guestTeam"] = dict(id=10, name="Ак Барс")
        self.assertIsNone(self.read())

    def test_partial_squads(self):
        for row in self.rows[1:]:
            with self.subTest(role=row["role"]):
                last = row["homePersons"].pop()
                self.assertIsNone(self.read())
                row["homePersons"].append(last)
        self.comp["personsByRole"] = self.rows[:1]  # До заявки бывают только тренеры.
        self.assertIsNone(self.read())

    def test_bad_identity_and_duplicate(self):
        first, second = self.rows[1]["homePersons"]
        for change in (dict(id=first["id"]), dict(number=first["number"]), dict(lastName=""),
                       dict(firstName="Семён", lastName="Вязовой"), dict(firstName="<a>")):
            with self.subTest(change=change):
                self.rows[1]["homePersons"][1] = dict(second, **change)
                self.assertIsNone(self.read())

    def test_source_unavailable(self):
        self.source.fetch.side_effect = TimeoutError()
        self.assertIsNone(self.read())
        self.source.fetch.reset_mock()
        self.source.se_match_id.return_value = None
        self.assertIsNone(self.read())
        self.source.fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
