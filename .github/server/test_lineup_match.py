"""Проверяем выбор версии, распознавание правок и адресатов без сети."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lineup_match as lm

with tempfile.TemporaryDirectory() as _tmp, patch.dict(os.environ, ZV_DATA=_tmp, BOT_TOKEN="test"):
    import api

DAY = "2026-12-06"
KO = api.ko_at(DAY, "16:30", api.UFA)
GAME = dict(o="Северсталь", home=True, kickoff=KO)
PHOTO = dict(src="hcsu61", g=["Семен Вязовой", "Иван Бочаров"],
             f=[["Егор Сучков", "Вадим Шипачев", "Данил Алалыкин"],
                ["Мэттью Маджо", "Джек Родуолд", "Девин Броссо"],
                ["Александр Жаровский", "Максим Загребин", "Алан Шайхлисламов"],
                ["Артём Горшков", "Владислав Ефремов", "Максим Кузнецов"]],
             d=[["Александр Алексеев", "Никита Зоркин"], ["Ярослав Цулыгин", "Евгений Кулик"],
                ["Дин Стюарт", "Сергей Варлов"], ["Руслан Педан", "Александр Комаров"]], cap={"Вадим Шипачев": "К"})
ROSTER = lm.players(PHOTO)


def listing(src, names=ROSTER):
    return dict(src=src, roster=names)


def post(text="Наш состав на игру с «Северсталью»", stamp=KO-3600):
    return dict(text=text, id=123, ts=stamp, photos=["https://cdn4.telesco.pe/roster.jpg"])


class MatchLineup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls = []
        self.rows, self.images = {}, {}
        self.posts = {}

        def fake(method, **params):
            self.calls.append((method, params))
            return {"ok": True, "result": {"message_id": len(self.calls)}}

        for ctx in (patch.object(api, "DATA", tmp.name), patch.object(api, "TOKEN", "test"),
                    patch.object(api, "PAGE", str(Path(__file__).resolve().parents[2]/"index.html")),
                    patch.object(api, "calendar", return_value={DAY:GAME}), patch.object(api, "LIVE", {}),
                    patch.object(api, "_cache", {}), patch.object(api, "_lineup_try", {"t": 0}),
                    patch.object(api, "tg", side_effect=fake), patch.dict(os.environ, ZV_OWNER_ID="101"),
                    patch.object(api, "tg_posts", side_effect=lambda p:p),
                    patch.object(lm, "_pictures", {}), patch.object(lm.sostav, "read", side_effect=self.recognize),
                    patch("urllib.request.urlopen", side_effect=AssertionError("сеть отключена"))):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.at = KO-3000
        self.content = b"original"
        self.count = 0
        self.images = {self.content: PHOTO}
        api.load("subs").update({"101":{"on":True, "events_sal":["lineup"]},
                                 "102":{"on":True, "events_sal":["lineup"]},
                                 "103":{"on":True}, "104":{"on":False,"events_sal":["lineup"]}})
        api.load("groups")["-4"] = {"on":True}

    def recognize(self, raw, page):
        self.count += 1
        return self.images[raw]

    def tick(self):
        self.at += 121
        readers = {s: (lambda *a, r=r:r) for s, r in self.rows.items()}
        return api.lineup_tick(self.at, lambda u:self.posts.get(u, []), lambda u:self.content, readers)

    def current(self):
        return api.public_lineup(self.at)

    def test_travel_predictions_bad_host_and_post_dates(self):
        for phrase in ("Наш состав на выезд", "Предполагаемый состав на матч", "Наш состав на сезон",
                       "Игроки на раскатке", "Состав на игру завтра утром"):
            self.assertFalse(list(lm.candidates([post(phrase)], GAME, self.at, "hcsu61")))
        self.assertFalse(list(lm.candidates([post(stamp=KO-86400)], GAME, self.at, "hcsu61")))
        self.assertFalse(lm._photo("https://cdn4.telesco.pe.example.com/img"))
        self.assertFalse(list(lm.candidates([post("Состав на матч с «Ак Барсом»")], GAME, self.at, "hcsu61")))

    def test_duplicate_player_and_short_roster(self):
        self.assertIsNone(lm.valid(listing("khl", ROSTER[:15]), {}))
        self.assertIsNone(lm.valid(listing("khl", ROSTER[:-1]+[ROSTER[0]]), {}))
        self.assertIsNone(lm.valid(listing("khl", ["<script>"] + ROSTER[1:]), {}))

    def test_fallback_and_more_specific_data(self):
        self.rows["sports"] = listing("sports")
        self.assertFalse(self.tick())
        self.rows["se"] = listing("se", list(reversed(ROSTER)))
        self.assertTrue(self.tick())
        self.assertEqual(len(self.current()["roster"]), 22)
        self.assertNotIn("f", self.current())
        self.rows["khl"] = listing("khl", [n.replace("ё","е").replace("Маджо","Маджио") for n in ROSTER])
        self.assertFalse(self.tick())
        self.assertEqual(len(self.calls), 2)
        self.assertIn("khl", self.current()["sources"])
        self.posts[api.TG_CHANNEL] = [post()]
        self.assertTrue(self.tick())
        self.assertEqual(self.current()["changes"], ["Опубликованы звенья"])
        self.assertEqual(self.current()["f"], PHOTO["f"])
        self.assertNotIn("receipts", self.current())

    def test_correction_same_post_same_url_restart(self):
        self.posts[api.TG_CHANNEL] = [post()]
        self.assertTrue(self.tick())
        self.assertEqual({p["chat_id"] for _,p in self.calls}, {101,102})
        self.assertFalse(self.tick())
        self.assertEqual(self.count, 1)
        self.assertEqual(len(self.calls), 2)
        self.content = b"ocr failed"
        self.images[self.content] = {"error":"не разобрано"}
        self.assertFalse(self.tick())
        self.assertEqual(self.current()["f"], PHOTO["f"])
        self.content = b"corrected"
        new = copy.deepcopy(PHOTO)
        new["f"][3][-1] = "Глеб Кузьмин"
        self.images[self.content] = new
        self.assertTrue(self.tick())
        self.assertEqual(self.current()["revision"], 2)
        self.assertIn("В заявке — Глеб Кузьмин", self.current()["changes"])
        self.assertIn("Вне заявки — Максим Кузнецов", self.current()["changes"])
        self.assertEqual(sum(t=="editMessageText" for t,_ in self.calls), 2)
        self.assertEqual(len(self.calls), 6)
        api._cache.clear()
        self.assertFalse(self.tick())
        self.assertEqual(len(self.calls), 6)

    def test_two_copies_need_independent_confirmation(self):
        self.posts["https://t.me/s/hockeyufa"] = [post()]
        self.posts["https://t.me/s/greenmachine_blog"] = [post()]
        self.assertFalse(self.tick())
        self.assertEqual(self.calls, [])
        self.rows["sports"] = listing("sports")
        self.assertTrue(self.tick())
        self.assertEqual(self.current()["f"], PHOTO["f"])
        self.assertEqual(self.count, 1)

    def test_units_and_temporary_loss(self):
        self.rows["khl"] = dict(listing("khl"), starters=ROSTER[:6], units={k:PHOTO[k] for k in ("g","f","d")})
        self.assertTrue(self.tick())
        self.assertNotIn("f", self.current())
        self.assertIn("units", self.current())
        self.rows["khl"] = listing("khl")
        self.assertFalse(self.tick())
        self.assertIn("units", self.current())
        self.assertIn("starters", self.current())
        self.rows.clear()
        self.assertFalse(self.tick())
        self.assertEqual(self.current()["revision"], 1)

    def test_changed_protocol_replaces_wrong_lines(self):
        self.posts[api.TG_CHANNEL] = [post()]
        self.rows["khl"] = listing("khl")
        self.assertTrue(self.tick())
        self.rows["khl"] = listing("khl",ROSTER[:-1]+["Григорий Панин"])
        self.assertTrue(self.tick())
        self.assertNotIn("f", self.current())
        self.assertIn("Григорий Панин", self.current()["roster"])
        self.assertNotIn("hcsu61", self.current()["sources"])
        self.rows.clear()
        self.assertFalse(self.tick())
        self.assertIn("Григорий Панин", self.current()["roster"])

    def test_cancelled_or_final(self):
        self.posts[api.TG_CHANNEL] = [post()]
        for flag in ("cancelled", "fin"):
            api.LIVE = {"d":DAY,flag:True}
            self.assertFalse(self.tick())
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
