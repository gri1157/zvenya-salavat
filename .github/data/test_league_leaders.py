"""Проверка локального среза КХЛ и защиты от неполного обновления. Без сети."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import league_leaders as ld
import check_khl_totals as totals


class IceTime(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-23"
        self.team = dict(khl_id=38, id=7, name=ld.SALAVAT, gp=1, gf=1, ga=2)
        self.player = dict(khl_id=44, team={"id": 7}, name="Игрок Первый", role="защитник",
                           gp=1, g=0, a=0, pm=-1, toi_avg=480)
        self.game = dict(d=self.day, gf=1, ga=2, o="Нефтехимик", h=0, dr=[0])
        self.archive = {"123": dict(id=123, d=self.day, h="Нефтехимик", a=ld.SALAVAT, s=[2, 1])}
        self.data = dict(RAW=[[4, "Первый Игрок", "D", 1, 0, 0, -1, 2, "07:06"]],
                         AH=[[self.day, 1, 0, [], [[0, 426, -1, 1]]]], GAMES=[self.game],
                         TOI_BAD={}, TOI_REF={self.day: {"0": [426, 2]}})

    def page(self):
        return "\n".join("const " + k + "=" + ld.dump(v) + ";" for k, v in self.data.items())

    def check(self):
        return totals.check_times(*(self.data[k] for k in ("AH", "GAMES", "TOI_REF", "TOI_BAD")))

    def event(self, seconds):
        stats = dict(toi=seconds/60, si=16 if seconds else 0, shots=1, pim=2, hits=0, bls=0, fo=1, goals=0)
        p = dict(khl_id=44, match_stats=[dict(id=k, val=v) for k, v in stats.items()])
        return dict(id=1, khl_id=123, game_state_key="finished", outer_stage_id=ld.SEASON, score="2:1",
                    start_at=1798043400000, team_a={"name": "Нефтехимик"},
                    team_b={"name": ld.SALAVAT, "players": [p]})

    def test_independent_average_and_precise_game_seconds(self):
        with patch.object(ld, "mobile", side_effect=AssertionError):
            updated = ld.sync_ice(self.page(), self.team, [self.player], self.archive)
            self.assertEqual(ld.read_const(updated, "RAW")[0][8], "08:00")
            self.assertEqual(ld.read_const(updated, "AH"), self.data["AH"])
            self.assertEqual(ld.sync_ice(updated, self.team, [self.player], self.archive), updated)
        self.assertEqual(self.check(), ([], []))
        self.data["AH"][0][4][0][1] += 1
        self.assertTrue(self.check()[0])
        self.data["AH"][0][4][0][1] = None
        self.assertTrue(self.check()[0])

    def test_no_stale_or_ambiguous_average(self):
        for players in [[dict(self.player, gp=2)], [dict(self.player, toi_avg=-1)], [self.player]*2]:
            with self.assertRaises(ValueError):
                ld.sync_ice(self.page(), self.team, players, self.archive)
        with self.assertRaises(ValueError):
            ld.sync_ice(self.page(), dict(self.team, gf=2), [self.player], self.archive)
        for ev in [dict(self.event(426), start_at=0), dict(self.event(426), team_a={"name": "Барыс"})]:
            with self.assertRaises(ValueError):
                ld.ice_reference(self.game, {0: self.player}, ev)

    def test_missing_then_published_once(self):
        self.data["AH"][0][4][0][1] = None
        self.data["TOI_REF"][self.day]["0"][0] = None
        self.assertTrue(self.check()[0])
        self.data["TOI_BAD"][self.day] = [0]
        self.assertEqual(self.check(), ([], [self.day]))
        event = self.event(0)
        self.assertEqual(ld.ice_reference(self.game, {0: self.player}, event), {"0": [None, 2]})
        with patch.object(ld, "mobile", side_effect=[[{"event": event}], {"event": self.event(426)}]) as read:
            html = ld.sync_ice(self.page(), self.team, [self.player], self.archive, True)
            self.assertEqual(ld.read_const(html, "TOI_BAD"), {})
            self.assertEqual(ld.read_const(html, "AH")[0][4][0][1], 426)
            self.assertEqual(ld.read_const(html, "RAW")[0][8], "08:00")
            self.assertEqual(ld.sync_ice(html, self.team, [self.player], self.archive, True), html)
            self.assertEqual(read.call_count, 2)

    def test_secondary_requires_protocol(self):
        refs = {self.day: {"0": [None, 2]}}
        def confirm(field, a, b):
            return totals.confirmed_secondary(field, 0, self.data["RAW"][0], refs, a, b)
        self.assertTrue(confirm("М", "0", "0"))
        self.assertTrue(confirm("Шв", "0", "4"))
        self.assertFalse(confirm("Г", "1", "1"))
        self.assertFalse(confirm("М", "0", "2"))
        refs[self.day]["0"] = [426, 0]
        self.assertFalse(confirm("М", "0", "0"))
        self.assertFalse(confirm("Шв", "4", "4"))


class TestLeaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (ld.BASE.parents[1] / "index.html").read_text()
        cls.data = {k: ld.read_const(cls.page, k) for k in ("LD_SNAPSHOT", "LGS", "LGG")}
        cls.cache = json.loads((ld.BASE / "league-leader-actions.json").read_text())

    def test_complete_snapshot(self):
        rows = self.data["LGS"] + self.data["LGG"]
        self.assertEqual(len(rows), len(set(r[-1] for r in rows)))
        self.assertEqual(len({r[0] for r in self.data["LGS"]}), 22)
        self.assertEqual(len({r[0] for r in self.data["LGG"]}), 22)
        self.assertEqual(self.data["LD_SNAPSHOT"]["games"], len(self.cache))
        self.assertEqual(self.data["LD_SNAPSHOT"]["d"], max(d[0][0] for d in self.cache.values()))
        gp = ld.Counter(t for stamp, _ in self.cache.values() for t in stamp[1:3])
        self.assertEqual(self.data["LD_SNAPSHOT"]["gp"], gp)
        self.assertEqual(ld.update(self.page, self.data), self.page)
        for i in (0, 1, 2):
            self.assertEqual(sum(r[(8, 10, 11)[i]] for r in self.data["LGS"]),
                             sum(r[i + 1] for _, pack in self.cache.values() for r in pack))

    def test_incomplete_update(self):
        for partial in ("LGS", "LGG"):
            with self.assertRaises(ValueError):
                ld.update(self.page, {**self.data, partial: self.data[partial][1:]})
        with self.assertRaises(ValueError):
            ld.update(self.page, {**self.data, "LD_SNAPSHOT": {"d": "2000-01-01"}})

    def test_cached_and_new(self):
        def game(key):
            return dict(id=key, d="2026-12-16", h="Клуб", a=ld.SALAVAT, s=[6,5], sh=[32,34], hit=[8,10], blk=[17,26])
        games = {str(i): game(i) for i in [1, 2]}
        rows = {k: [ld.signature(g), [[8, 3, 0, 1]]] for k, g in games.items()}
        with patch.object(ld, "game_events", return_value={"2": rows["2"]}) as collect:
            self.assertEqual(ld.actions(games, {"1": rows["1"]}), rows)
            collect.assert_called_once_with([games["2"]])
        with patch.object(ld, "game_events", return_value={}) as collect:
            self.assertEqual(ld.actions(games, rows), rows)
            collect.assert_not_called()
            with self.assertRaises(ValueError):
                ld.actions(games, {"1": rows["1"]})

    def test_names(self):
        self.assertEqual(ld.full_name({"name": "Да Коста Стефан"}), "Стефан Да Коста")
        self.assertEqual(ld.full_name({"name": "Комаров Александр С."}), "Александр Комаров")


if __name__ == "__main__":
    unittest.main()
