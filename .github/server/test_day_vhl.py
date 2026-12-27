"""Карточки ВХЛ на архивной странице и в течение матча. Сеть и бот не нужны."""
import gzip
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import day_vhl as vhl


ROW = ["2026-12-09", "17:30", "Звезда", "Торос", "Москва", 449]
NOW = int(datetime.fromisoformat("2026-12-10T00:10:00+05:00").timestamp())
GID = "904444"
ARCHIVE = gzip.decompress((Path(__file__).parent/"fixtures/vhl-online-904444.html.gz").read_bytes()).decode()


def page(status="2 период", score="0:1", headers="0:0 0:1", items=""):
    return f'''<div class="game__header"><div class="game__status">{status}</div>
      <div class="game__header-center"><div class="game__num"> №449</div>09 дек 2026</div></div>
      <div class="game__team-name">Звезда</div>
      <div class="game__score">{score}</div><div class="game__timeline">{headers}</div>
      <div class="game__team-name">Торос</div>{items}'''


def goal(at="27:43", score="0-1", strength="БОЛ", team="Торос"):
    return f'''<div class="game-event-item game-event-item--go"><time>{at}</time>
      <p><b>{score}</b></p><p>{strength}</p>
      <p><strong>Изменение счета:</strong> {team}. <a href="//vhlru.ru/players/12/">21. Иванов Иван</a>
      , ассистенты: <a href="//vhlru.ru/players/13/">8. Петров Пётр</a></p></div>'''


PEN = '''<div class="game-event-item game-event-item--pn">
<time>26:33</time><strong>Удаление. </strong> Звезда.
<a href="//vhlru.ru/players/77/"><b>5. Семёнов Дмитрий</b></a>. 2 мин. Подножка.</div>'''
START = '<div class="game-event-item game-event-item--ga">19:55 Начало 2 периода</div>'
TABLE = '''<div class="table__container game-stats-teams__table"><table>
<thead><tr><th></th><th>Команда</th><th>Ш</th><th>БВ</th><th>ВВбр</th></tr></thead><tbody>
<tr><td></td><td>Звезда</td><td></td><td>13</td><td>11</td></tr>
<tr><td></td><td>Торос</td><td>1</td><td>18</td><td>13</td></tr></tbody></table></div>'''


def read(text, row=ROW, now=NOW):
    return vhl.load(row, GID, now, lambda url: text)


class VhlDetails(unittest.TestCase):
    def test_in_game_penalty_shot(self):
        # ВХЛ 904512, 20:22. Описание назначения буллита не даёт ни гола, ни штрафных минут.
        penalty = '<div class="game-event-item game-event-item--pn">20:22 Буллит (Звезда). Наказан.</div>'
        for label in ("ШБ", ""):
            shot = goal("20:22", strength=label).split(", ассистенты:")[0] + "</p><p>Штрафной бросок.</p></div>"
            g = read(page(items=shot+penalty))
            self.assertEqual([(r["time"], r["strength"], r["assists"]) for r in g["goals"]], [("20:22", label, [])])
            self.assertTrue(g["goals"][0]["penaltyShot"])
            self.assertEqual(g["pens"], [])
        self.assertFalse(read(page(score="0:0", headers="0:0 0:0", items=penalty))["goals"])

    def test_archive_both_sides_and_stats(self):
        get = Mock(return_value=ARCHIVE)
        game = vhl.load(ROW, GID, NOW, get)
        get.assert_called_once_with("https://online.vhlru.ru/online/904444.html")
        self.assertFalse(game["live"] or game["partial"])
        self.assertEqual([game["home"], game["away"], game["time"]], ["Звезда", "Торос", "19:30"])
        self.assertEqual(game["periods"], [[0, 1], [1, 1], [3, 0]])
        self.assertEqual(game["score"], [4, 2])
        self.assertEqual(game["stats"]["sog"], [37, 22])
        self.assertEqual(game["stats"]["fo"], [28, 26])
        for key, value in game["stats"].items():
            self.assertEqual([sum(row[key][s] for row in game["periodStats"]) for s in (0, 1)], value)
        first = game["goals"][0]
        self.assertEqual(len(game["goals"]), 6)
        self.assertEqual((first["time"], first["period"], first["who"], first["side"]),
                         ("01:52", 1, "Александр Чёрный", 1))
        self.assertEqual(first["assists"], ["Олег Седанцов", "Артём Набиев"])
        self.assertEqual([p["side"] for p in game["pens"]], [1, 1])
        self.assertEqual(game["pens"][1]["who"], "Командный штраф")
        self.assertEqual(game["pens"][1]["servedBy"], "Александр Чёрный")
        self.assertEqual(len(game["logoUrls"]), 2)
        self.assertTrue(all(url.startswith("https://img.khl.ru/") for url in game["logoUrls"]))

    def test_future_wrong_fixture_and_no_game(self):
        get = Mock(return_value=ARCHIVE)
        self.assertIsNone(vhl.load(ROW, GID, NOW-86400, get))
        for gid in ("", "123?bad", "../904444", 904444):
            self.assertIsNone(vhl.load(ROW, gid, NOW, get))
        get.assert_not_called()
        for idx, value in ((0, "2026-12-08"), (2, "Ижсталь"), (3, "Барс"), (5, 450)):
            row = list(ROW)
            row[idx] = value
            self.assertIsNone(read(ARCHIVE, row))
        self.assertIsNone(read(ARCHIVE, ROW[:2]+ROW[2:4][::-1]+ROW[4:]))
        self.assertIsNone(read("<h1>Все матчи дня</h1>"))
        self.assertIsNone(vhl.load(ROW, GID, NOW, Mock(side_effect=TimeoutError())))
        for status in ("матч не начался", "ожидание", "матч завершен", "матч перенесён", ""):
            self.assertIsNone(read(page(status, "0:0", "")))

    def test_clock_rollover_and_intermission(self):
        row = list(ROW)
        row[1] = "22:05"
        first = read(page("1-й период", "0:0", "0:0 0:0 0:0"), row)
        self.assertEqual(first["time"], "00:05")
        self.assertTrue(first["live"])
        self.assertEqual(first["periods"], [[0, 0]])
        self.assertEqual(first["stage"], "1")
        middle = read(page("перерыв", items=goal()+PEN+START), row)
        self.assertEqual(middle["stage"], "П")
        self.assertEqual(middle["periods"], [[0, 0], [0, 1]])

    def test_live_event_updates(self):
        game = read(page(items=goal()+PEN+START+TABLE))
        self.assertTrue(game["live"])
        self.assertEqual(game["stage"], "2")
        self.assertEqual(game["goals"][0]["assists"], ["Пётр Петров"])
        self.assertEqual(game["pens"][0]["reason"], "Подножка")
        self.assertEqual(game["periodStats"][1]["pp"], [0, 1])
        self.assertEqual(game["stats"]["sog"], [13, 18])
        changed = read(page("3 период", "1:1", "0:0 0:1 1:0",
                            goal("50:00", "1-1", "РАВ", "Звезда")+goal()+PEN+START+TABLE))
        self.assertEqual(changed["stage"], "3")
        self.assertEqual(changed["score"], [1, 1])
        self.assertEqual(changed["goals"][-1]["period"], 3)
        self.assertNotIn("sog", changed["stats"])  # Таблица ещё при счёте 0:1.

    def test_period_summary_with_minute(self):
        # ХК Тамбов — ХК Калуга, 23.12.2026. В таблице только броски в створ.
        end = '<div class="game-event-item game-event-item--ga">20:04 Окончание 2 периода</div>'
        summary = ('<div class="game-event-item game-event-item--co">'
                   '<time class="game-event-item__time">40 мин</time>'
                   '<p><strong>Статистика 2-го периода: </strong> Броски: 11-23 ; '
                   'Броски в створ: 10-10 ; Голы: 3-0 ; Вбрасывания: 9-11 ; '
                   'Блокированные броски: 8-1 ; Силовые приемы: 4-5 ; Штраф: 4-4</p></div>')

        def stats(items):
            game = read(page("перерыв", "6:3", "3:3 3:0", items + START))
            self.assertNotIn("shots", game["stats"])
            return game["periodStats"][1]

        self.assertEqual(stats(summary + end)["shots"], [11, 23])
        self.assertEqual(stats(summary + end)["sog"], [10, 10])
        for items in (end + summary, summary, summary.replace("40 мин", "31 мин") + end,
                      summary.replace("40 мин", "20 мин") + end,
                      summary.replace("3-0", "2-0") + end,
                      summary.replace("периода:", "периода к этой минуте:") + end):
            self.assertNotIn("shots", stats(items))

    def test_away_overtime_and_shootout(self):
        ot = read(page("матч завершен", "0:1ОТ", "0:0 0:0 0:0 0:1", goal("62:19")))
        self.assertEqual((ot["extra"], ot["goals"][0]["period"]), ("ОТ", 4))
        self.assertEqual(read(page("овертайм", "0:0", "0:0 0:0 0:0 0:0"))["stage"], "ОТ")
        so = read(page("матч завершен", "0:1Б", "0:0 0:0 0:0 0:0 0:1", goal("65:00", "0-1", "БУЛ")))
        self.assertEqual(so["score"], [0, 1])
        self.assertEqual(so["extra"], "Б")
        self.assertEqual(so["goals"], [])
        self.assertEqual(so["periods"], [[0, 0]]*4)
        self.assertNotIn("shootout", so)
        self.assertEqual(read(page("Серия бросков", "0:0", "0:0 0:0 0:0 0:0"))["stage"], "Б")

    def test_vhl_series_uses_last_attempt_not_match_winner(self):
        # ВХЛ 23.12.2026, №510 и №513. Лента от нового к старому.
        def attempt(score):
            return (f'<div class="game-event-item game-event-item--bu"><p>{score}</p>'
                    '<strong>Послематчевый буллит:&nbsp;</strong>Выполнил&nbsp;'
                    'игрок (Звезда). В воротах вратарь (Торос). Гол.</div>')

        periods = "0:1 0:0 1:0 0:0"
        goals = goal("45:00", "1-1", "РАВ", "Звезда") + goal("08:00")
        home = attempt("<b>3</b><span>-</span><b>2</b>") + attempt("2 - 2")
        result = read(page("матч завершен", "2:1 Б", periods+" 1:0", home+goals))
        self.assertEqual(result["shootout"], [3, 2])
        self.assertEqual((result["score"], result["stats"]["goals"]), ([2, 1], [1, 1]))
        self.assertEqual((len(result["periods"]), len(result["goals"])), (4, 2))
        away = attempt("1 - 2") + attempt("1 - 1")
        for status in ("буллиты", "матч завершен"):
            game = read(page(status, "1:2 Б", periods+" 0:1", away+goals))
            self.assertEqual(game["shootout"], [1, 2])
        for tally in ("0 - 0", "2 - 2", "2 - 1"):
            live = read(page("буллиты", "1:1", periods, attempt(tally)+goals))
            self.assertEqual(live["shootout"], [int(x) for x in tally.split(" - ")])
        for invalid in (away, attempt("2 - 2"), attempt("?")+home, ""):
            game = read(page("матч завершен", "2:1 Б", periods+" 1:0", invalid+goals))
            self.assertNotIn("shootout", game)
        self.assertNotIn("shootout", read(page("овертайм", "1:1", periods, home+goals)))

    def test_never_invent_events(self):
        anonymous = goal().replace('<a href="//vhlru.ru/players/12/">21. Иванов Иван</a>', "")
        for events in (goal(team="Ижсталь"), goal(team="Звезда"), goal(score="0-2"), anonymous, ""):
            game = read(page(items=events))
            self.assertEqual(game["goals"], [])
            self.assertNotIn("pp", game["stats"])
            self.assertTrue(game["partial"])
        self.assertEqual(len(read(page(items=goal()+goal()))["goals"]), 1)


if __name__ == "__main__":
    unittest.main()
