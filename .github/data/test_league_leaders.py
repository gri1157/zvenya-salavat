"""Проверка локального среза КХЛ и защиты от неполного обновления. Без сети."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import league_leaders as ld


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
