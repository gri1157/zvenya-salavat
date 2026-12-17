"""Фоновая сверка завершённой игры через настоящий разбор КХЛ без сети и рассылки."""
from contextlib import ExitStack
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch

import khl_final
from test_derby import api, DATA, DAY, GAME, KICK, event_doc, replay


class Refresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old = replay(False)["live"]
        for k in ("on", "kept"):
            old.pop(k, None)
        old["per"] = {"ps": [], "now": {"pim": [15, 9], "sog": [34, 32]}}
        old["goals"][0]["a"] = ["Ак Барс"]
        cls.old = old
        frame = {}
        for t in DATA["polls"]:
            frame.update(DATA["changes"].get(str(t), {}))
        cls.league = api.khl_live.parse(event_doc(frame, t), DAY, GAME)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.multiple(api, DATA=directory, LIVE={}, _cache={}))
        stack.enter_context(patch.object(khl_final, "_next", {}))
        stack.enter_context(patch.object(api, "calendar", return_value={DAY: GAME}))
        stack.enter_context(patch.object(api, "tg", side_effect=AssertionError("Telegram недоступен")))
        stack.enter_context(patch.object(api, "push", side_effect=AssertionError("Рассылки запрещены")))
        stack.enter_context(patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Сеть отключена")))
        self.source = stack.enter_context(patch.object(api.khl_live, "read", return_value=deepcopy(self.league)))
        api.load("finals")[DAY] = deepcopy(self.old)
        api.save("finals")
        self.now = KICK + 9 * 3600
        api.live_pinned(self.now)

    def test_fix_and_restart(self):
        self.assertTrue(khl_final.refresh(api, self.now))
        self.assertFalse(khl_final.refresh(api, self.now + 5))
        self.source.assert_called_once()
        self.assertEqual(set(api._cache), {"finals"})
        api._cache.clear()
        api.live_pinned(self.now + 100)
        self.assertEqual(api.LIVE["source"], "КХЛ")
        self.assertEqual(api.LIVE["per"]["now"]["pim"], [31, 15])
        self.assertEqual(len(api.LIVE["per"]["ps"]), 3)
        self.assertEqual(len(api.LIVE["pens"]), 14)
        self.assertEqual(api.LIVE["goals"][0]["a"], [])
        self.assertEqual(api.LIVE["goals"][-1]["a"], ["Владислав Ефремов"])
        self.assertEqual([g["at"] for g in api.LIVE["goals"]], [g["at"] for g in self.old["goals"]])

    def test_reject_other_result(self):
        for i, k in enumerate((None, dict(self.league, h=7), dict(self.league, code="3st-period"))):
            self.source.return_value = k
            self.assertFalse(khl_final.refresh(api, self.now + 400*i))
            self.assertEqual(api.load("finals")[DAY], self.old)

    def test_current_game_is_untouched(self):
        api.LIVE.pop("kept")
        self.assertFalse(khl_final.refresh(api, self.now))
        self.source.assert_not_called()


if __name__ == "__main__":
    unittest.main()
