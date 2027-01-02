"""Проверяем выбор версии, распознавание правок и адресатов без сети."""
import copy
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from email import policy
from email.parser import BytesParser
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lineup_match as lm
import lineup_notice
import lineup_card
import farm_sostav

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
INVITE = ("Перед матчем заходите в кофейню „Алоха“ на Ленина, 66. "
          "Там работают два Эрика, которые классно делают кофе.\n\n"
          "Берите кофе, который вам по душе. Мне по душе раф Сникерс.")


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

    def test_three_clubs_share_one_image_slot_even_after_error(self):
        opened, release, overlap = threading.Event(), threading.Event(), threading.Event()
        ready = threading.Barrier(3)

        def decode(stream):
            if stream.read() == b"toros":
                opened.set()
                self.assertTrue(release.wait(5))
            elif not release.is_set():
                overlap.set()
            raise OSError("bad picture")

        def other(fn, image):
            ready.wait(5)
            return fn(image)

        with patch("PIL.Image.open", side_effect=decode) as image_open, ThreadPoolExecutor(3) as pool:
            toros = pool.submit(farm_sostav.words, b"toros")
            try:
                self.assertTrue(opened.wait(5))
                tolpar = pool.submit(other, farm_sostav.words, b"tolpar")
                sal = pool.submit(other, lm.sostav.cells, b"sal")
                ready.wait(5)
                self.assertFalse(overlap.wait(0.1))
            finally:
                release.set()
            for job in toros, tolpar, sal:
                with self.assertRaisesRegex(OSError, "bad picture"):
                    job.result(5)
            self.assertEqual(image_open.call_count, 3)

    def test_tesseract_one_thread_only_in_child(self):
        from PIL import Image
        image = Image.new("L", (10, 10))
        with patch.dict(os.environ, OMP_THREAD_LIMIT="4", TESSDATA_PREFIX="fixture"), \
                patch.object(api, "_ocr", {}), patch("subprocess.run") as run:
            run.return_value.stdout, run.return_value.stderr = "rus", ""
            lm.sostav._tess(image, "eng", 7)
            farm_sostav._tess(image, 11, wl=True)
            self.assertTrue(api.ocr_status()["ok"])
            self.assertEqual(os.environ["OMP_THREAD_LIMIT"], "4")
            self.assertEqual([c.kwargs["timeout"] for c in run.call_args_list], [30, 60, 10])
            for c in run.call_args_list:
                self.assertEqual(c.args[0][0], "tesseract")
                self.assertEqual(c.kwargs["env"]["OMP_THREAD_LIMIT"], "1")
                self.assertEqual(c.kwargs["env"]["TESSDATA_PREFIX"], "fixture")

    def test_interrupted_farm_job_is_rediscovered_but_completed_post_is_not(self):
        pending = []
        with patch.object(api, "_ftg", {}), patch.object(api, "ftg_run", side_effect=pending.append), \
                patch.object(api, "page_cached", return_value=[post("Состав на матч")]), \
                patch.object(api, "fetch_bytes", return_value=b"image"), patch.object(api, "farm_img_save"), \
                patch.object(api, "moves_data", return_value={}), patch.object(api, "farm_names", return_value=[]), \
                patch.object(farm_sostav, "read", return_value={"names": ["Игрок"]}) as read:
            def tick():
                self.at += 121
                return api.farm_tg_lineup("toros", DAY, self.at)

            def restart():
                api._ftg.clear()
                api._cache.pop("ftg", None)
                pending.clear()

            self.assertIsNone(tick())
            self.assertIsNone(tick())
            self.assertEqual(len(pending), 1)
            restart()
            self.assertIsNone(tick())
            pending.pop()()
            restart()
            self.assertEqual(tick(), ["Игрок"])
            self.assertEqual(api.ftg()["toros|" + DAY]["posts"], [123])
            self.assertEqual(pending, [])
            read.assert_called_once()
            self.assertEqual(self.calls, [])

    def test_club_captain_missing_right_parenthesis(self):
        # Гостевая карточка клуба 23.12.2026, четвёртая пара. Варианты чтения одной ячейки.
        texts = ["ПАНИН (Ю _", "_ ПАНИНЮ —", "ПАНИН К _", "_ ПАНИН(Ю —",
                 "ПАНИН (К _", "ПАНИН (К", "_ ПАНИН(Ю"]
        roster = {"ПАНИН": [("Григорий Панин", 11, "D")], "КОМАРОВ": [("Александр Комаров", 8, "D")]}

        def marks(variants, other=None):
            cells = [dict(kind="D", num=[11], text=variants)]
            if other:
                cells.append(dict(kind="D", num=[8], text=other))
            result, bad = lm.sostav.match(cells, roster)
            self.assertFalse(bad)
            return [cell["cap"] for cell in result]

        self.assertEqual(marks(texts), ["К"])
        self.assertEqual(marks(["ПАНИН (A", "ПАНИН (А _"]), ["А"])
        self.assertEqual(marks(["ПАНИН (К", "ПАНИН (К"]), [None])
        self.assertEqual(marks(["ПАНИН К", "ПАНИН К _"]), [None])
        self.assertEqual(marks(["ПАНИН", "ЧУЖОЙ (К", "ЧУЖОЙ (К _"]), [None])
        self.assertEqual(marks(texts + ["ПАНИН (А"]), [None])
        self.assertEqual(marks(texts + ["ПАНИН (А)"]), ["А"])
        self.assertEqual(marks(["ПАНИН (КЛ", "ПАНИН (КЛ _"]), [None])
        self.assertEqual(marks(texts, ["КОМАРОВ (К)"]), [None, "К"])
        self.assertEqual(marks(texts, ["КОМАРОВ (К", "КОМАРОВ (К _"]), [None, None])

    def test_captain_survives_restart_and_league_confirmation(self):
        day = "2026-12-23"
        kickoff = api.ko_at(day, "21:30", api.UFA)
        api.calendar.return_value = {day: dict(o="Нефтехимик", home=False, kickoff=kickoff)}
        self.at = kickoff - 3600
        rec = copy.deepcopy(PHOTO)
        rec["f"][1][0] = "Шелдон Ремпал"
        rec["f"][2][2] = "Мэттью Маджо"
        rec["d"][0][1] = "Дин Стюарт"
        rec["d"][2] = ["Никита Зоркин", "Никита Щербаков"]
        rec["d"][3][0] = "Григорий Панин"
        rec["cap"] = {"Григорий Панин": "К", "Вадим Шипачев": "А", "Владислав Ефремов": "А"}
        self.posts[api.TG_CHANNEL] = [post("Наш состав на игру против «Нефтехимика»", self.at)]
        self.images[self.content] = rec
        api.save("subs")
        self.assertTrue(self.tick())
        self.assertFalse(api.load("lineups")[day]["home"])
        self.assertEqual(self.current()["cap"], rec["cap"])
        self.assertEqual([method for method, _ in self.calls], ["sendPhoto", "sendPhoto"])
        from PIL import Image
        for _, params in self.calls:
            self.assertEqual(Image.open(io.BytesIO(params["photo"])).size, (1080, 1596))
            self.assertNotIn("Алоха", api.col.payload(params)["caption"])
        api._cache.clear()
        lm._pictures.clear()
        self.rows["khl"] = listing("khl", list(reversed(lm.players(rec))))
        self.assertFalse(self.tick())
        self.assertIn("khl", self.current()["sources"])
        self.assertEqual(self.current()["revision"], 1)
        self.assertEqual(len(self.calls), 2)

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

    def test_photo_multipart_buttons_and_deadline(self):
        from PIL import Image
        self.posts[api.TG_CHANNEL] = [post()]
        self.assertTrue(self.tick())
        self.assertEqual(len(self.calls), 2)
        for method, params in self.calls:
            self.assertEqual(method, "sendPhoto")
            body, kind = api._tg_payload(params)
            msg = BytesParser(policy=policy.default).parsebytes(
                ("Content-Type: " + kind + "\r\n\r\n").encode() + body)
            fields = {p.get_param("name", header="Content-Disposition"):p.get_payload(decode=True)
                      for p in msg.iter_parts()}
            self.assertEqual(fields["photo"], params["photo"])
            image = Image.open(io.BytesIO(fields["photo"]))
            self.assertEqual(image.size, (1080, 1824))
            with Image.open(Path(__file__).with_name("aloha.png")) as ribbon:
                self.assertEqual(image.crop((0, 1596, 1080, 1824)).tobytes(), ribbon.tobytes())
            caption = fields["caption"].decode()
            headline = "В заявке «Салавата» 22 игрока"
            self.assertEqual(caption, headline + "\nПрогнозы принимаем до 16:20 по Уфе.\n\n" + INVITE)
            entities = json.loads(fields["caption_entities"])
            self.assertEqual([(e["type"], caption[e["offset"]:e["offset"]+e["length"]]) for e in entities],
                             [("bold", headline), ("blockquote", INVITE), ("bold", "„Алоха“"), ("bold", "раф Сникерс.")])
            reused = json.loads(api._tg_payload(dict(params, photo="cached"))[0])
            self.assertEqual((reused["caption"], reused["caption_entities"]), (caption, entities))
            buttons = json.loads(fields["reply_markup"])["inline_keyboard"][0]
            self.assertEqual([b["text"] for b in buttons], ["Открыть состав", "Мой прогноз"])
            self.assertEqual([b["web_app"]["url"].split("#")[1] for b in buttons], ["lineup-"+DAY, "game"])
        rec = dict(PHOTO, ok=True, revision=2, date=DAY, kickoff=KO, home=True, opp="Северсталь", cap={})
        lineup_notice.send(api, rec, KO-api.GDEAD)
        edit = next(p for t,p in self.calls if t=="editMessageMedia")
        self.assertEqual(edit["media"]["media"], "attach://photo")
        self.assertEqual(len(edit["reply_markup"]["inline_keyboard"][0]), 1)
        self.assertNotIn("Прогнозы", edit["media"]["caption"])
        self.assertEqual(edit["media"]["caption"].count(INVITE), 1)
        self.assertIn("caption_entities", edit["media"])
        self.assertEqual(len(self.calls), 6)
        for method, params in self.calls:
            if method == "sendMessage":
                self.assertNotIn("Алоха", api.col.payload(params)["text"])

    def test_kickoff_and_public_card_do_not_reuse_home_ribbon(self):
        from PIL import Image
        rec = dict(PHOTO, ok=True, date=DAY, kickoff=KO, home=True, opp="Северсталь")
        home = lineup_card.build(rec, api.PAGE, aloha=True)
        plain = lineup_card.build(rec, api.PAGE)
        self.assertEqual(Image.open(io.BytesIO(home)).crop((0, 0, 1080, 1596)).tobytes(),
                         Image.open(io.BytesIO(plain)).tobytes())
        self.assertIs(lineup_card.build(rec, api.PAGE, aloha=True), home)
        lineup_notice.send(api, rec, KO)
        self.assertEqual(len(self.calls), 2)
        for method, params in self.calls:
            self.assertEqual(method, "sendPhoto")
            self.assertEqual(params["photo"], plain)
            self.assertNotIn("Алоха", api.col.payload(params)["caption"])

    def test_missing_ribbon_keeps_photo_and_long_changes_keep_priority(self):
        rec = dict(PHOTO, ok=True, date=DAY, kickoff=KO, home=True, opp="Северсталь")
        plain = lineup_card.build(rec, api.PAGE)
        lineup_card._render.cache_clear()
        self.addCleanup(lineup_card._render.cache_clear)
        with patch("pathlib.Path.with_name", side_effect=FileNotFoundError), redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lineup_card.build(rec, api.PAGE, aloha=True), plain)
        self.assertEqual(log.getvalue().strip(), "Полоса «Алохи» недоступна, отправляем обычную карточку")
        for limit in (1024, 4096):
            title = "📋" + "я" * (limit - 4 - len(INVITE))
            fitted = lineup_notice._invite(title, limit)
            self.assertEqual(fitted.body, title + "\n\n" + INVITE)
            self.assertEqual(fitted.entities[1]["offset"], limit - len(INVITE))
            self.assertIs(type(lineup_notice._invite(title + "!", limit)), str)
            self.assertEqual(lineup_notice._invite(title + "!", limit), title + "!")

    def test_explicit_rejection_vs_lost_answer(self):
        def fake(method, **p):
            self.calls.append((method, p))
            if p["chat_id"] == 101:
                raise TimeoutError()
            if method == "sendPhoto":
                return {"ok":False, "error_code":400}
            return {"ok":True, "result":{"message_id":2}}
        api.tg.side_effect = fake
        self.posts[api.TG_CHANNEL] = [post()]
        self.assertTrue(self.tick())
        api._cache.clear()
        self.assertFalse(self.tick())
        self.assertEqual([t for t,p in self.calls if p["chat_id"]==101], ["sendPhoto"])
        self.assertEqual([t for t,p in self.calls if p["chat_id"]==102], ["sendPhoto", "sendMessage"])
        fallback = next(json.loads(api._tg_payload(p)[0]) for t,p in self.calls if t=="sendMessage")
        self.assertIn("Егор Сучков", fallback["text"])
        self.assertEqual(fallback["text"].count(INVITE), 1)
        self.assertIn("entities", fallback)

    def test_no_resend_after_upgrade_or_mid_batch_restart(self):
        api.save("subs")
        rec = dict(PHOTO, ok=True, revision=1, date=DAY, kickoff=KO, home=True, opp="Северсталь")
        with patch.object(lineup_notice.lineup_card, "build", return_value=None):
            self.assertEqual(lineup_notice.send(api, rec, self.at)["ok"], 2)
        api._cache.clear()
        self.assertEqual(lineup_notice.send(api, rec, self.at)["ok"], 2)
        self.assertEqual([t for t,p in self.calls], ["sendMessage"]*2)
        state = api.load("lineup_notices")[DAY]
        state.pop("done")
        state["targets"] = ["101","102"]
        state["receipts"] = {"101":"Нет подтверждения Telegram"}
        state["sent"] = {}
        api.save("lineup_notices")
        api._cache.clear()
        self.calls.clear()
        self.assertEqual(lineup_notice.send(api, rec, self.at)["fail"], 1)
        self.assertEqual([(t,p["chat_id"]) for t,p in self.calls], [("sendPhoto",102)])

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
        self.assertEqual(sum(t=="sendPhoto" for t,_ in self.calls), 2)
        self.assertEqual(sum(t=="editMessageMedia" for t,_ in self.calls), 2)
        self.assertEqual(sum(t=="sendMessage" and "Глеб Кузьмин" in p["text"] for t,p in self.calls), 2)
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
