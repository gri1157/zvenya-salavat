"""python3 .github/server/test_lineup_sports.py — без сети и Telegram."""
import json
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

from lineup_sports import read

DAY = "2026-12-16"
START = DAY + "T19:30:00+03:00"
GAME = {"home": False, "o": "Ак Барс", "kickoff": datetime.fromisoformat(START).timestamp()}
HOST = "https://www.sports.ru"
CALENDAR = HOST + "/hockey/club/salavat/calendar/"
MATCH = "/hockey/match/ak-bars-vs-salavat/"
CAL = ('<tr><td><a href="/hockey/match/2026-12-16/">16.12.2026</a></td>'
       '<td><a href="' + MATCH + '">превью</a></td></tr>'
       '<tr><td><a href="/hockey/match/2026-12-18/">18.12.2026</a></td>'
       '<td><a href="/hockey/match/123456/">матч</a></td></tr>')
SAL = "Салават Юлаев"


def lineup(home=False, size=22, opp="Ак Барс"):
    teams = [SAL, opp] if home else [opp, SAL]
    event = {"@type": "SportsEvent", "startDate": START, "homeTeam": {"name": teams[0]},
             "awayTeam": {"name": teams[1]}}
    labels = "".join('<img alt="Логотип команды — ' + t + '">' for t in teams)
    # Вторая колонка в исходном HTML есть, даже когда выбраны хозяева.
    columns, state = [], []
    for k, name in enumerate(teams):
        side = ("home", "away")[k]
        rows, fields = "", []
        for i in range(size):
            role = "ВР" if i < 2 else "НАП" if i < 14 else "ЗЩ"
            person = ("Иван " if name == SAL else "Петр ") + "Игрок" + chr(1072 + i)
            profile = str(i + 1)
            if i == 2 and name == SAL:
                person, profile = "М. Кузнецов", "maxim-kuznetsov"
            rows += (f'<div class="player"><div class="player__number"><span>{i + 1}</span></div>'
                     f'<a class="player__avatar" href="/hockey/person/{profile}/">'
                     f'<img alt="Хоккеист {person}"></a><div class="player__position">{role}</div></div>')
            fields.append('{jerseyNumber:a,fieldPosition:b}')
        style = 'display:none;' if k else ''
        columns.append(f'<div class="flex-container wrapper" style="{style}">{rows}</div>')
        state.append(side + ':{players:[' + ','.join(fields) + ']}')
    return ('<script type="application/ld+json">' + json.dumps(event, ensure_ascii=False) + '</script>'
            '<div analytic-id="lineup" name="lineups"><section>' + labels
            + '<div data-testid="team-switcher-selected-home"></div>' + ''.join(columns)
            + '</section></div><script>"hockey-online-lineups":{' + ','.join(state) + '}</script>')


class SportsLineups(unittest.TestCase):
    def run_read(self, page, game=GAME, cal=CAL):
        self.api = SimpleNamespace(SR=HOST, fetch=Mock(side_effect=[cal, page]))
        return read(self.api, DAY, game)

    def test_roster_both_sides_no_invented_lines(self):
        for home, size, mid in [(True, 21, "/hockey/match/1947522/"), (False, 22, MATCH)]:
            result = self.run_read(lineup(home, size), dict(GAME, home=home), CAL.replace(MATCH, mid))
            self.assertEqual(set(result), {"src", "roster"})
            self.assertEqual(result["src"], "sports")
            self.assertEqual(len(result["roster"]), size)
            self.assertEqual(result["roster"][2], "Максим Кузнецов")
            self.assertTrue(all("Петр" not in s for s in result["roster"]))
            self.assertEqual([c.args[0] for c in self.api.fetch.call_args_list],
                             [CALENDAR, HOST + mid + "lineups/"])

    def test_wrong_game_or_reused_slug(self):
        self.assertIsNone(self.run_read(lineup(True)))
        self.assertIsNone(self.run_read(lineup(opp="Амур")))
        self.assertIsNone(self.run_read(lineup().replace(DAY, "2026-12-01")))
        self.assertIsNone(self.run_read(lineup().replace("19:30", "19:00")))
        self.assertIsNone(self.run_read(lineup(opp="Динамо Москва"), dict(GAME, o="Динамо Мн")))
        self.assertTrue(self.run_read(lineup(opp="Динамо Москва"), dict(GAME, o="Динамо М")))

    def test_missing_day_or_unpublished(self):
        self.assertIsNone(self.run_read(lineup(), cal=CAL.replace(MATCH, "")))
        self.assertEqual(self.api.fetch.call_count, 1)
        self.assertIsNone(self.run_read(lineup().replace("<section>", "<section>Составы еще не объявлены")))
        self.assertIsNone(self.run_read("<html></html>"))
        self.assertIsNone(self.run_read(TimeoutError()))

    def test_reject_incomplete_ambiguous_or_duplicate_players(self):
        self.assertIsNone(self.run_read(lineup(size=19)))
        for before, after in [("Иван Игрока", "Иван Игрокб"), ("Иван Игрока", "И. Игрока"),
                              ("maxim-kuznetsov", "another-player"), (">ВР<", ">ЗЩ<"),
                              ("<span>20</span>", "<span>21</span>"), ("person/20/", "person/21/"),
                              ('class="player__position"', 'class="missing"'),
                              ('class="player"', 'class="hidden"'),
                              ("display:none", ""), ("Логотип команды — Ак Барс", "Логотип команды — Амур"),
                              ("jerseyNumber:a", 'jerseyNumber:"99"')]:
            with self.subTest(before=before):
                self.assertIsNone(self.run_read(lineup().replace(before, after)))


if __name__ == "__main__":
    unittest.main()
