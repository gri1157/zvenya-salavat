"""Проверка входных границ разметки Pro без сети и видеофайла."""
import unittest

import goal_analysis


class Analysis(unittest.TestCase):
    def setUp(self):
        self.src = dict(start=2.5, fps=25, frames=[[[8, "g", 0, 0]], [[8, "g", 30, 28]]],
                        puck=[[23, 20], None], numbers={"8": "72?"}, phases=[dict(t=2.5, label="Передача")])

    def test_no_invented_data(self):
        self.assertEqual(goal_analysis.validate(dict(self.src, token="private"), 3), self.src)
        src = dict(self.src, frames=[[[8, "g", 0, 0]], []])
        self.assertEqual(goal_analysis.validate(src, 3), src)

    def test_inconsistent_file(self):
        for diff in [dict(fps=0), dict(fps=True), dict(start=float("nan")), dict(start=3.1),
                     dict(frames=[[], []]), dict(puck=[None]), dict(puck=[None, [1, 28.5]]),
                     dict(phases=[dict(t=1, label="Атака")]), dict(numbers={"5": "9"}),
                     dict(numbers={"8": "32<script>"}), dict(phases=[dict(t=2.51, label="<svg>")])]:
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                goal_analysis.validate(dict(self.src, **diff), 3)

    def test_tracks(self):
        for row in [[[8, "g", 2, 2], [8, "g", 5, 2]], [[8, "y", 0, 0]], [[8, "g", 31, 5]],
                    [[1, "g", float("inf"), 5]], [[2, "g", False, 1]], [[9, "g", -1, 1]]]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                goal_analysis.validate(dict(self.src, frames=[self.src["frames"][0], row]), 3)


if __name__ == "__main__":
    unittest.main()
