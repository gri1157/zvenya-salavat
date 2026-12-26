"""Офлайн. Прикрепление повтора, перемотка MP4 и права на разметку Pro."""
import io
import json
import os
import tempfile
import unittest
from email import message_from_bytes
from itertools import count
from pathlib import Path
from unittest.mock import patch

import goal_media as clips

OWNER, DAY, TOKEN = 901, "2026-12-06", "test-token-private"
GOAL = ("sal", DAY, 2, 1)
COMMAND = "/goal sal 2026-12-06 2:1"
DATA = tempfile.TemporaryDirectory()
with patch.dict(os.environ, ZV_DATA=DATA.name, BOT_TOKEN=TOKEN):
    import api


def box(tag, content):
    return (len(content) + 8).to_bytes(4, "big") + tag + content


# Заголовки H.264 длительностью 10,5 с. Не требуются ffmpeg, запись игры или внешняя сеть.
MVHD = box(b"mvhd", bytes(12) + (1000).to_bytes(4, "big") + (10500).to_bytes(4, "big"))
STSD = box(b"stsd", bytes(8) + box(b"avc1", bytes(80)))
TRAK = box(b"trak", box(b"mdia", box(b"minf", box(b"stbl", STSD))))
MP4 = box(b"ftyp", b"isom0000") + box(b"mdat", bytes(65536)) + box(b"moov", MVHD + TRAK)
JSON = json.dumps(dict(start=1, fps=30, frames=[[[2, "g", 5, 7]], []], puck=[[6, 7], None],
                       unknown=TOKEN, numbers={"2": "72?"})).encode()


def message(mid=111, caption=COMMAND, doc=False, **extra):
    media = (dict(document=dict(file_id="private-tracks", file_name="goal.json")) if doc
             else dict(video=dict(file_id=f"private-video-{mid}", mime_type="video/mp4")))
    return {"message_id": mid, "chat": dict(id=OWNER, type="private"), "from": dict(id=OWNER),
            "caption": caption, **media, **extra}


def request(path, byte_range=None, head=False, user=None):
    # Настоящий обработчик HTTP без сокетов.
    h = api.H.__new__(api.H)
    h.request_version, h.command = "HTTP/1.1", "HEAD" if head else "GET"
    h.requestline = f"{h.command} {path} {h.request_version}"
    h.path, h.wfile, h.headers = path, io.BytesIO(), {}
    if byte_range is not None:
        h.headers["Range"] = byte_range
    h.user = lambda: {"id": str(user)} if user else None
    (h.do_HEAD if head else h.do_GET)()
    line, rest = h.wfile.getvalue().split(b"\r\n", 1)
    headers, body = rest.split(b"\r\n\r\n", 1)
    return int(line.split()[1]), message_from_bytes(headers), body


class GoalMedia(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.video, self.json, self.path = MP4, JSON, None
        self.messages, self.files = [], []
        self.message_ids = count(17)
        live = dict(on=True, d=DAY, home=False, us=2, them=1, goals=[dict(us=1, them=0), dict(us=2, them=1)])
        for target in (patch.dict(os.environ, ZV_OWNER_ID=str(OWNER)), patch.object(api, "DATA", work.name),
                       patch.object(api, "TOKEN", TOKEN), patch.object(api, "_cache", {}),
                       patch.object(api, "LIVE", live), patch.object(api, "TL", {"toros": live.copy()}),
                       patch.object(api, "calendar", return_value={DAY: {"home": False}}),
                       patch.object(api, "tg", self.tg), patch.object(clips, "_pending", {}),
                       patch.object(clips, "_start", lambda fn, *args: fn(*args)),
                       patch.object(clips._telegram, "open", self.download),
                       patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("Внешняя сеть"))):
            target.start()
            self.addCleanup(target.stop)

    def tg(self, method, **params):
        self.messages.append((method, params))
        if method == "getFile":
            path = "videos/file_44.mp4" if "video" in params["file_id"] else "documents/file_75.json"
            return {"ok": True, "result": {"file_path": self.path or path}}
        mid = params["message_id"] if "message_id" in params else next(self.message_ids)
        return {"ok": True, "result": {"message_id": mid}}

    def download(self, url, timeout):
        self.files.append(url)
        data = self.json if url.endswith(".json") else self.video
        f = io.BytesIO(data)
        f.headers, f.status = {"Content-Length": str(len(data))}, 200
        return f

    def upload(self, *args, **kwargs):
        api.bot_update({"message": message(*args, **kwargs)})
        return clips.public(api, *GOAL)

    def finished_game(self):
        api.calendar.return_value[DAY].update(o="Соперник")
        goals = [dict(t=90, mine=False, us=0, them=1), dict(t=160, mine=True, us=1, them=1),
                 dict(t=740, mine=True, us=2, them=1)]
        api.LIVE.update(o="Соперник", goals=goals, fin=True)
        final = dict(api.LIVE, goals=[dict(g) for g in goals])
        api.load("finals")[DAY] = final
        return final

    def test_withdrawn_clip(self):
        self.finished_game()
        bad = next(iter(clips._REJECTED))
        api.load(clips.STORE)[clips._key(*GOAL)] = {"id": bad, "file_id": "invalid"}
        self.assertFalse(clips.lookup(api, *GOAL))
        self.assertFalse(clips._by_id(api, bad))
        self.assertFalse(api._goal_file(*GOAL))
        self.assertFalse(clips.recent(api, "sal"))

    def test_public_final_replays(self):
        path = "/api/public/goal-replays/" + DAY
        self.finished_game()
        self.upload()
        ours = self.upload(112, doc=True)
        self.assertTrue(ours["analysis"])
        self.upload(113, caption=f"/goal toros {DAY} 2:1")
        # Загрузка второго файла уже после снятия трансляции. В ответе порядок голов, а не загрузок.
        api.LIVE.clear()
        self.upload(114, caption=f"/goal sal {DAY} 0:1")
        away = clips.public(api, "sal", DAY, 0, 1)
        self.messages.clear()
        code, headers, body = request(path)
        self.assertEqual((code, headers["Cache-Control"]), (200, "no-store"))
        rows = [dict(d=DAY, us=0, them=1, t=90, mine=False, replay={"id": away["id"]}),
                dict(d=DAY, us=2, them=1, t=740, mine=True, replay={"id": ours["id"]})]
        self.assertEqual(json.loads(body), {"items": rows})
        self.assertEqual(request("/api/goal/recent")[0], 401)
        self.assertEqual(request("/api/goal/" + ours["id"])[0], 401)
        clips.cancel(api, *GOAL)
        self.assertEqual(json.loads(request(path)[2]), {"items": rows[:1]})
        (clips._dir(api) / (away["id"] + ".mp4")).unlink()
        self.assertEqual(json.loads(request(path)[2]), {"items": []})
        self.assertFalse(self.messages)

    def test_public_final_replays_reject_unverified(self):
        path = "/api/public/goal-replays/"
        self.upload()
        self.assertFalse(json.loads(request(path + DAY)[2])["items"])
        final = self.finished_game()
        self.assertEqual(len(json.loads(request(path + DAY)[2])["items"]), 1)
        for day in ("2026-12-07", "2026-12-32", "20261206", "..", "%2F"):
            self.assertEqual(json.loads(request(path + day)[2]), {"items": []})
        for change in ({"cancelled": True}, {"fin": False}, {"goals": []}):
            with patch.dict(api.LIVE, change):
                self.assertEqual(json.loads(request(path + DAY)[2]), {"items": []})
        api.LIVE.clear()
        goals = final["goals"]
        for change in ({"d": "2026-12-05"}, {"fin": False}, {"cancelled": True}, {"o": "Другая команда"},
                       {"home": True}, {"sync": "conflict"}, {"us": 1}, {"goals": goals + goals[-1:]},
                       {"goals": goals[1:]}, {"goals": goals * 12}):
            with patch.dict(final, change):
                self.assertEqual(json.loads(request(path + DAY)[2]), {"items": []})
        for change in ({"mine": 1}, {"us": 3}, {"t": 160}, {"t": -1}, {"cancelled": True}):
            with patch.dict(goals[-1], change):
                self.assertEqual(json.loads(request(path + DAY)[2]), {"items": []})

    def test_public_final_shootout_does_not_invent_last_goal(self):
        final = self.finished_game()
        self.upload()
        self.upload(115, caption=f"/goal sal {DAY} 1:1")
        api.LIVE.clear()
        final.update(x="Б", goals=final["goals"][:2])
        self.assertEqual([(g["us"], g["them"]) for g in api.public_sal_replays(DAY)], [(1, 1)])

    def test_owner_private_and_known_score(self):
        for extra in [{"from": {}}, {"from": {"id": 2}}, {"from": {"id": OWNER, "is_bot": True}},
                      {"chat": dict(type="private", id=2)}, {"chat": dict(type="group", id=OWNER)}]:
            self.assertFalse(clips.bot_message(api, message(**extra)))
        with patch.dict(os.environ, ZV_OWNER_ID=""):
            self.assertFalse(clips.bot_message(api, message()))
        self.assertFalse(self.messages)
        for bad in ["/goal sal 2026-12-06 1:2", "/goal tolpar 2026-12-06 2:1",
                    "/goal sal 2026-12-07 2:1", "https://example.invalid/goal.mp4", "/goals"]:
            self.assertIsNone(self.upload(caption=bad))
        self.assertIsNone(self.upload(doc=True))
        self.assertIsNone(self.upload(media_group_id=4))
        self.assertIsNone(self.upload(has_protected_content=True))
        self.assertFalse(self.files)
        reply = api.bot_update({"message": {"chat": {"type": "private", "id": OWNER}, "from": {"id": OWNER}, "text": "/goal"}})
        self.assertIn(COMMAND, reply["text"])

    def test_mp4_document_is_cached_as_video_but_never_reuses_document_as_video_id(self):
        doc = dict(file_id="private-doc", file_name="Гол.MP4", mime_type="video/mp4", file_size=len(MP4))
        self.path = "documents/file_76.mp4"
        api.load("subs")[str(OWNER)] = {"on": True}
        api.push("Гол!", groups=False, kind="goal", goal=GOAL[1:])
        self.messages.clear()
        with patch.object(clips, "JSON_MAX", 20), patch.object(api, "APP", "https://review.test"):
            replay = self.upload(doc=True, document=doc)
            self.assertEqual(self.upload(112, doc=True, document=doc), replay)
        edits = [params for method, params in self.messages if method == "editMessageMedia"]
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["message_id"], 17)
        self.assertEqual(edits[0]["media"]["media"], "https://review.test/api/public/goal/" + replay["id"] + ".mp4")
        self.assertNotIn("private-doc", str(edits))
        record = clips.lookup(api, *GOAL)
        self.assertEqual(record["doc_id"], doc["file_id"])
        self.assertNotIn("file_id", record)
        self.assertNotIn("private-doc", str(replay))
        self.assertEqual(request("/api/public/goal/" + replay["id"] + ".mp4")[2], MP4)
        self.assertEqual(len(self.files), 1)
        self.path = None
        self.assertTrue(self.upload(113, doc=True)["analysis"])
        self.assertTrue(self.upload(114, doc=True, document=doc)["analysis"])
        self.assertEqual(len(self.files), 2)

    def test_invalid_document_rejected_before_publication(self):
        doc = dict(file_id="private-doc", file_name="goal.mp4", mime_type="video/mp4")
        for overrides in (dict(file_name="goal.mov"), dict(mime_type="video/webm"), dict(mime_type=None),
                          dict(file_size=clips.VIDEO_MAX+1)):
            self.assertIsNone(self.upload(doc=True, document=dict(doc, **overrides)))
        self.path = "videos/file_77.mp4"
        self.assertIsNone(self.upload(doc=True, document=doc))
        self.assertFalse(self.files)
        self.path = "documents/file_77.mp4"
        self.video = MP4.replace(b"avc1", b"hvc1")
        self.assertIsNone(self.upload(doc=True, document=doc))
        self.assertEqual(len(self.files), 1)

    def test_reply_and_late_video_edit_only_original(self):
        api.load("subs")[str(OWNER)] = {"on": True}
        api.push("Гол!", groups=False, kind="goal", goal=GOAL[1:])
        reply = dict(message_id=17)
        self.assertIsNone(self.upload(reply_to_message=reply, caption="/goal toros 2026-12-06 2:1"))
        self.assertIsNone(self.upload(reply_to_message=dict(message_id=18), caption=""))
        self.messages.clear()
        replay = self.upload(reply_to_message=reply, caption="")
        self.assertEqual(replay, self.upload(reply_to_message=reply, caption=""))
        self.assertEqual([k for k, _ in self.messages], ["getFile", "editMessageMedia", "sendMessage"])
        edit = self.messages[1][1]
        self.assertEqual((edit["chat_id"], edit["message_id"], edit["media"]["media"]), (OWNER, 17, "private-video-111"))
        self.assertTrue(self.messages[-1][1]["disable_notification"])
        api._cache.clear()
        self.assertEqual(clips.public(api, *GOAL), replay)
        self.assertEqual(clips.lookup(api, *GOAL)["duration"], 10.5)
        live = request("/api/public/live")[2]
        self.assertEqual(json.loads(live)["goals"][-1]["replay"], replay)
        self.assertNotIn(b"private", live)
        self.assertNotIn("replay", api.LIVE["goals"][-1])
        self.assertIsNone(clips.public(api, "toros", *GOAL[1:]))
        self.assertIsNone(clips.public(api, "sal", DAY, 1, 2))

    def test_three_away_goals_uploaded_out_of_order(self):
        # В протоколе первыми стоят хозяева. В API и команде /goal первым идёт «Салават».
        ko = api.ko_at(DAY, "16:30")
        api.calendar.return_value[DAY].update(kickoff=ko, o="Соперник")
        api.LIVE.clear()
        api.load("subs")[str(OWNER)] = dict(on=True, events_sal=["goal"])
        goals = [(90, "Первый", 1, 0), (120, "Второй", 1, 1), (160, "Третий", 1, 2)]
        se = dict(period=1, goals=[], state={"code": "live"})
        with patch.object(api, "read_sources", return_value={"СЭ": se}), \
                patch.object(api, "bot_name", return_value="test_bot"), \
                patch.object(api, "sr_match_id", return_value=None), \
                patch.object(api, "sr_assists", return_value=[]), \
                patch.object(api, "sm_goals", return_value=[]), \
                patch.object(api, "our_surnames", return_value=set()):
            for goal in goals:
                se["goals"].append(goal)
                api.live_tick(ko + goal[0])
            api.live_tick(ko + 180)
        self.assertEqual([method for method, _ in self.messages], ["sendMessage"] * 3)
        originals = [p for _, p in self.messages]
        for i, (_, who, home, away) in enumerate(goals):
            self.assertIn(who, originals[i]["text"])
            self.assertIn(f"Соперник {home}:{away} Салават Юлаев", originals[i]["text"])
        api._cache.pop("goal_notices")  # Квитанции должны восстановиться с диска.
        self.messages.clear()
        ids = [None] * 3
        for mid, i in enumerate((2, 0, 1), 111):
            self.video = MP4 + box(b"free", bytes([i]))
            self.upload(mid, caption="", reply_to_message={"message_id": 17 + i})
            method, edited = self.messages[-2]
            self.assertEqual((method, edited["chat_id"], edited["message_id"]), ("editMessageMedia", OWNER, 17 + i))
            self.assertEqual(edited["media"]["media"], f"private-video-{mid}")
            wire = json.loads(api._tg_payload(originals[i])[0])
            self.assertEqual(edited["media"]["caption"], wire["text"])
            self.assertEqual(edited["media"]["caption_entities"], wire["entities"])
            self.assertIn(f"{goals[i][2]} Соперник\n{goals[i][3]} Салават Юлаев", wire["text"])
            self.assertEqual(edited["reply_markup"], originals[i]["reply_markup"])
            feed = json.loads(request("/api/public/live")[2])
            self.assertEqual([(g["us"], g["them"]) for g in feed["goals"]], [(0, 1), (1, 1), (2, 1)])
            ids[i] = feed["goals"][i]["replay"]["id"]
            self.assertEqual([g.get("replay", {}).get("id") for g in feed["goals"]], ids)
            self.assertEqual(request("/api/public/goal/" + ids[i] + ".mp4")[2], self.video)
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(all(p["disable_notification"] for m, p in self.messages if m == "sendMessage"))

        # После смены источника доступны только цифры на табло. По мере восстановления
        # протокола повторы переходят в строки своих событий по одному, без пропусков.
        protocol = api.LIVE["goals"]
        scores = [(0, 1), (1, 1), (2, 1)]
        for n in range(4):
            api.LIVE["goals"] = protocol[:n]
            feed = json.loads(request("/api/public/live")[2])
            pending = feed.get("score_replays", [])
            self.assertEqual([(g["us"], g["them"]) for g in pending], scores[n:][::-1])
            all_goals = feed.get("goals", []) + pending[::-1]
            self.assertEqual([g["replay"]["id"] for g in all_goals], ids)
            self.assertEqual(feed.get("score_replay", {}).get("id"), ids[-1] if n < 3 else None)

        # Для первого гола есть разметка, остальные по-прежнему разбираются вручную.
        self.upload(114, caption=f"/goal sal {DAY} 0:1", doc=True)
        api._cache.pop(clips.STORE)
        items = json.loads(request("/api/goal/recent", user=OWNER)[2])["items"]
        self.assertEqual([x["replay"]["id"] for x in items], ids[::-1])
        self.assertEqual([x["who"] for x in items], [g[1] for g in reversed(goals)])
        self.assertEqual([x["replay"]["analysis"] for x in items], [False, False, True])
        for i, clip in enumerate(ids):
            path = "/api/goal/" + clip
            self.assertEqual(request(path, user=2)[0], 403)
            data = json.loads(request(path, user=OWNER)[2])
            if i == 0:
                self.assertEqual(data["numbers"], {"2": "72?"})
            else:
                self.assertEqual(data, {"manual": True})

    def test_confirmed_score_board_without_farm_notification(self):
        state = api.TL["toros"]
        state.update(goals=[], sync="conflict")
        caption = COMMAND.replace("sal", "toros")
        self.upload(caption=caption)
        self.assertFalse(self.files)
        state.update(sync="agree")
        self.upload(caption=caption)
        replay = clips.public(api, "toros", *GOAL[1:])
        self.assertTrue(replay)
        self.assertEqual(api.with_replays("toros", state)["score_replay"], replay)
        self.assertNotIn("editMessageMedia", [method for method, _ in self.messages])
        self.assertIsNone(clips.public(api, *GOAL))

    def test_two_scoreboard_replays_cancelled_without_receipts(self):
        # Протокол ещё пуст, Telegram подавлен из-за приоритета «Салавата».
        state = api.TL["toros"]
        state.update(goals=[], score_only=True, sync="agree", them=0)
        ids = []
        for us in (1, 2):
            state["us"] = us
            self.upload(110 + us, caption=f"/goal toros {DAY} {us}:0")
            feed = api.with_replays("toros", state)
            ids.append(feed["score_replay"]["id"])
            self.assertEqual([g["replay"]["id"] for g in feed["score_replays"]], ids[::-1])
        self.assertFalse(api.load("goal_notices"))
        self.assertNotIn("editMessageMedia", [method for method, _ in self.messages])

        # В состоянии осталось только последнее табло. При отмене до 0:0 нужно
        # отозвать и ролик к 1:0, иначе он вернётся при следующей шайбе.
        api._score_correction("toros", DAY, dict(goals=[], last_score=[2, 0]), False, 0, 0)
        api._cache.pop(clips.STORE)
        for us in (0, 1, 2):
            state["us"] = us
            feed = api.with_replays("toros", state)
            self.assertNotIn("score_replay", feed)
            self.assertNotIn("score_replays", feed)
        for clip in ids:
            self.assertEqual(request("/api/public/goal/" + clip + ".mp4")[0], 404)
            self.assertEqual(request("/api/goal/" + clip, user=OWNER)[0], 404)

    def test_late_farm_goal_needs_observed_score(self):
        state = api.TL["toros"]
        state.update(goals=[], score_only=True, sync="agree", us=2, them=1)
        st = dict(goals=[], last_score=[2, 1], agreed_scores=[[1, 0], [2, 1]])
        api.load("sent")[DAY + "t-toros"] = st
        self.assertFalse(clips._confirmed(api, "toros", DAY, 1, 1))
        self.upload(111, caption=f"/goal toros {DAY} 1:0")
        self.assertEqual(api.with_replays("toros", state)["score_replays"][0]["us"], 1)
        api._score_correction("toros", DAY, st, False, 0, 0)
        self.assertEqual(st["agreed_scores"], [])
        self.assertFalse(clips._confirmed(api, "toros", DAY, 1, 0))

    def test_get_head_and_seeking(self):
        path = "/api/public/goal/" + self.upload()["id"] + ".mp4"
        for wanted, status, data in [(None, 200, MP4), ("bytes=0-1", 206, MP4[:2]),
                                     ("bytes=612-", 206, MP4[612:]), ("bytes=-19", 206, MP4[-19:]),
                                     ("bytes=65535-99999", 206, MP4[65535:])]:
            for head in (True, False):
                code, hdr, body = request(path, wanted, head)
                self.assertEqual((code, body), (status, b"" if head else data))
                self.assertEqual(hdr["Content-Type"], "video/mp4")
                self.assertEqual(int(hdr["Content-Length"]), len(data))
                self.assertEqual(hdr["Accept-Ranges"], "bytes")
                self.assertNotIn(TOKEN, str(hdr))
                if wanted:
                    self.assertTrue(hdr["Content-Range"].endswith("/" + str(len(MP4))))
        for bad in ("bytes=-0", "bytes=10-2", "bytes=999999-", "bytes=0-1,3-5", "bytes=oops"):
            code, hdr, body = request(path, bad)
            self.assertEqual((code, body, hdr["Content-Range"]), (416, b"", f"bytes */{len(MP4)}"))
        for invalid in ("0" * 32, "%2e%2e%2fsubs.json", "private-video-111"):
            self.assertEqual(request("/api/public/goal/" + invalid + ".mp4")[0], 404)
        self.assertEqual(len(self.files), 1)

    def test_same_video_retries_failed_edit_without_resetting_analysis(self):
        api.load("subs")[str(OWNER)] = {"on": True}
        api.push("Гол!", groups=False, kind="goal", goal=GOAL[1:])

        def failed_edit(method, **params):
            result = self.tg(method, **params)
            return {"ok": False} if method == "editMessageMedia" else result

        with patch.object(api, "tg", failed_edit):
            first = self.upload()
        annotated = self.upload(112, doc=True)
        self.assertTrue(annotated["analysis"])
        self.assertEqual(first["id"], annotated["id"])
        self.messages.clear()
        self.assertEqual(self.upload(113, video=message()["video"]), annotated)
        self.assertEqual(self.upload(114, video=message()["video"]), annotated)
        self.assertEqual([name for name, _ in self.messages], ["editMessageMedia", "sendMessage", "sendMessage"])

    def test_pro_only_validated_tracks_and_replacement(self):
        first = self.upload()
        path = "/api/goal/" + first["id"]
        self.assertFalse(first["analysis"])
        self.assertEqual(json.loads(request(path, user=OWNER)[2]), {"manual": True})
        self.assertTrue(self.upload(112, doc=True)["analysis"])
        self.assertEqual(request(path)[0], 401)
        self.assertEqual(request(path, user=2)[0], 403)
        self.assertEqual(request("/api/goal/recent", user=2)[0], 403)
        status, _, data = request(path, user=OWNER)
        self.assertEqual((status, json.loads(data)["numbers"]["2"]), (200, "72?"))
        self.assertNotIn(TOKEN.encode(), data)
        self.json = b'{"frames":[]}'
        self.assertTrue(self.upload(113, doc=True)["analysis"])
        self.assertEqual(request(path, user=OWNER)[2], data)
        second = self.upload(114)
        self.assertNotEqual(second["id"], first["id"])
        self.assertFalse(second["analysis"])
        self.assertEqual(request(path, user=OWNER)[0], 404)
        self.assertEqual(request("/api/public/goal/" + first["id"] + ".mp4")[0], 404)
        self.assertEqual(len(list((Path(api.DATA) / "goal-media").iterdir())), 1)

    def test_invalid_or_oversized_media_never_replaces_clip(self):
        old = self.upload()
        for self.path in ("https://example.invalid/goal.mp4", "videos/../x", "documents/file_1.json",
                          "videos/file_1.mp4?auth=bad"):
            self.assertEqual(self.upload(112), old)
        self.path = None
        self.assertEqual(len(self.files), 1)
        for self.video in (b"no", MP4[:-5], MP4.replace(b"avc1", b"hvc1"), MP4.replace(b"mdat", b"free")):
            self.assertEqual(self.upload(112), old)
        self.video = MP4
        with patch.object(clips, "VIDEO_MAX", 20):
            self.assertEqual(self.upload(112), old)
        with patch.object(clips._telegram, "open", side_effect=OSError(TOKEN)):
            self.assertEqual(self.upload(112), old)
        with patch.object(api, "save", side_effect=OSError("диск заполнен")):
            self.assertEqual(self.upload(112), old)
        self.assertNotIn(TOKEN, str(self.messages))
        self.assertEqual(len(list((Path(api.DATA) / "goal-media").iterdir())), 1)

    def test_cancel_during_upload_and_owner_changed(self):
        old = self.upload()
        with patch.object(clips, "_start") as pending:
            self.upload(112, doc=True)
            fn, *args = pending.call_args.args
        clips.cancel(api, *GOAL)
        new = self.upload(113)
        fn(*args)
        self.assertFalse(clips.public(api, *GOAL)["analysis"])
        self.assertIsNone(clips.analysis(api, old["id"]))
        with patch.object(clips, "_start") as pending:
            self.upload(114)
            fn, *args = pending.call_args.args
        with patch.dict(os.environ, ZV_OWNER_ID="777"):
            fn(*args)
        self.assertEqual(clips.public(api, *GOAL), new)
        clips.cancel(api, *GOAL)
        self.assertFalse(clips.recent(api, "sal"))
        self.assertEqual(request("/api/public/goal/" + new["id"] + ".mp4")[0], 404)

    def test_recent_order_and_bounded_storage(self):
        self.upload()
        self.upload(112, caption=COMMAND.replace("2:1", "1:0"))
        items = json.loads(request("/api/goal/recent", user=OWNER)[2])["items"]
        self.assertEqual([g["us"] for g in items], [2, 1])
        self.assertNotIn("private", str(items))
        with patch.object(clips, "CACHE_MAX", len(MP4) * 2):
            self.upload(113, caption=COMMAND.replace("sal", "toros"))
        self.assertEqual([g["us"] for g in clips.recent(api, "sal")], [1])
        self.assertEqual([g["us"] for g in clips.recent(api, "toros")], [2])
        self.assertEqual(len(list((Path(api.DATA) / "goal-media").iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
