"""Видео голов в Telegram. Без сетевых вызовов и настоящих подписчиков."""
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

_data = tempfile.TemporaryDirectory()
os.environ.update(ZV_DATA=_data.name, BOT_TOKEN="test", ZV_OWNER_ID="101")
import api


DAY = "2026-12-06"
KO = api.ko_at(DAY, "16:30")
HOME = dict(o="Северсталь", home=True, kickoff=KO)
GOAL = ("sal", DAY, 1, 0)
CLIP = "private-telegram-file-id"


class GoalNotification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.files, self.calls = {}, []
        self.subs = {"101": {"on": True}, "102": {"on": True, "events_sal": ["start"], "m_toros": "fin"},
                     "103": {"on": False}, "104": {"on": True, "goals": False}}

        def send(method, **params):
            self.calls.append((method, params))
            return {"ok": True, "result": {"message_id": len(self.calls)}}

        self.send = send
        for p in (
            patch.dict(os.environ, ZV_OWNER_ID="101"),
            patch.object(api, "DATA", tmp.name),
            patch.object(api, "LIVE", {}),
            patch.object(api, "_cache", {"subs": self.subs, "groups": {"-1": {"on": True}, "-2": {"on": False}}}),
            patch.object(api, "tg", side_effect=send),
            patch.object(api, "bot_name", return_value="test_bot"),
            patch.object(api, "our_surnames", return_value={"Сучков"}),
            patch.object(api, "sr_match_id", return_value=None),
            patch.object(api, "sr_assists", return_value=[]),
            patch.object(api, "sm_goals", return_value=[]),
            patch.object(api.time, "sleep"),
            patch.object(api.urllib.request, "urlopen", side_effect=AssertionError("network")),
            patch.object(api.goal_media, "lookup", side_effect=lambda _, *k: self.files.get(k, {})),
            patch.object(api.goal_media, "cancel", side_effect=lambda _, *k: self.files.pop(k, None)),
        ):
            p.start()
            self.addCleanup(p.stop)

    def notify(self, silent=False):
        return api.push("Гол 1:0", kind="goal", goal=GOAL[1:], silent=silent, **api.chat_mk(DAY))

    def methods(self):
        return [name for name, _ in self.calls]

    def buttons(self):
        return [x["reply_markup"]["inline_keyboard"][0][0] for _, x in self.calls]

    def test_ready_video_groups_prefs_and_assists(self):
        self.files[GOAL] = dict(file_id=CLIP)
        ids = self.notify(silent=True)
        self.assertEqual(ids, [[101, 1], [-1, 2]])
        self.assertEqual(self.methods(), ["sendVideo"] * 2)
        for _, x in self.calls:
            self.assertEqual(x["video"], CLIP)
            self.assertEqual(x["caption"], "Гол 1:0")
            self.assertTrue(x["supports_streaming"] and x["disable_notification"])
        buttons = self.buttons()
        self.assertIn("web_app", buttons[0])
        self.assertIn("url", buttons[1])
        self.assertNotIn(CLIP, json.dumps([api.BOTLOG, api.load("delivery"), api.load("goal_notices")]))
        self.calls.clear()
        p = dict(t=89, t0=100, head="Гол", who="Сучков", us=1, them=0, msgs=ids)
        with patch.object(api, "sr_assists", return_value=["Жаровский"]):
            api.assists_tick(DAY, HOME, {"pend": [p]}, 130)
        self.assertEqual(self.methods(), ["editMessageCaption"] * 2)
        self.assertTrue(all("Жаровский" in x["caption"] for _, x in self.calls))
        self.assertEqual(self.buttons(), buttons)
        self.assertEqual(api.replay_attached(*GOAL), 0)

    def test_late_video_after_restart(self):
        ids = self.notify()
        api._edit_goal(*GOAL, ids, "Сучков (Жаровский)")
        buttons = self.buttons()[:2]
        self.assertEqual(self.methods(), ["sendMessage"] * 2 + ["editMessageText"] * 2)
        api._cache.pop("goal_notices")
        self.assertEqual(api.replay_target(101, 1), GOAL)
        self.assertIsNone(api.replay_target(102, 1))
        self.assertIsNone(api.replay_target(101, 2))
        self.assertTrue(api.replay_known(*GOAL))
        self.assertFalse(api.replay_known("nat", *GOAL[1:]))
        self.files[GOAL] = dict(file_id=CLIP)
        self.subs["103"]["on"] = True
        self.calls.clear()
        self.assertEqual(api.replay_attached(*GOAL), 2)
        self.assertEqual(self.methods(), ["editMessageMedia"] * 2)
        self.assertCountEqual([[x["chat_id"], x["message_id"]] for _, x in self.calls], ids)
        for _, x in self.calls:
            self.assertEqual(x["media"], dict(type="video", media=CLIP, caption="Сучков (Жаровский)", supports_streaming=True))
        self.assertEqual([x["reply_markup"]["inline_keyboard"][0][0] for _, x in
                          sorted(self.calls, key=lambda c: c[1]["chat_id"] < 0)], buttons)
        api._cache.pop("goal_notices")
        self.assertEqual(api.replay_attached(*GOAL), 0)
        self.subs["101"]["events_sal"] = []
        self.files[GOAL] = dict(file_id="replacement")
        self.assertEqual(api.replay_attached(*GOAL), 1)
        self.assertEqual(self.calls[-1][1]["chat_id"], -1)

    def test_late_video_partial_delivery(self):
        self.subs.update({str(uid): {"on": True} for uid in range(201, 251)})
        ids = self.notify()
        self.files[GOAL] = dict(file_id=CLIP)
        failed = {203, 220, 246}
        self.calls.clear()

        def sometimes_unavailable(method, **p):
            if p["chat_id"] in failed:
                return {"ok": False, "error_code": 429}
            return self.send(method, **p)

        with patch.object(api, "tg", side_effect=sometimes_unavailable):
            self.assertEqual(api.replay_attached(*GOAL), len(ids) - len(failed))
        api._cache.pop("goal_notices")
        self.assertEqual(api.replay_attached(*GOAL), len(failed))
        self.assertEqual(api.replay_attached(*GOAL), 0)
        self.assertCountEqual([[x["chat_id"], x["message_id"]] for _, x in self.calls], ids)
        self.assertEqual(set(self.methods()), {"editMessageMedia"})

    def test_owner_responds_before_last_receipt(self):
        attached = []
        job = threading.Thread(target=lambda: attached.append(api.replay_attached(*GOAL)), daemon=True)

        def send(method, **params):
            if method == "sendMessage" and params["chat_id"] == -1:
                self.assertEqual(api.replay_target(101, 1), GOAL)
                self.assertTrue(api.replay_known(*GOAL))
                self.files[GOAL] = dict(file_id=CLIP)
                job.start()
            return self.send(method, **params)

        api.tg.side_effect = send
        self.notify()
        job.join(2)
        self.assertEqual(attached, [2])
        self.assertEqual(self.methods(), ["sendMessage"] * 2 + ["editMessageMedia"] * 2)
        self.assertFalse(api._GOAL_SENDING)

    def test_explicit_rejection_falls_back_to_text(self):
        self.files[GOAL] = dict(file_id=CLIP)

        def send(method, **params):
            if method == "sendVideo" and params["chat_id"] == -1:
                return {"ok": False, "error_code": 400}
            return self.send(method, **params)

        api.tg.side_effect = send
        msgs = self.notify()
        self.assertEqual(self.methods(), ["sendVideo", "sendMessage"])
        api._edit_goal(*GOAL, msgs, "Уточнение")
        self.assertEqual(self.methods()[-2:], ["editMessageCaption", "editMessageText"])
        self.assertEqual(api.replay_attached(*GOAL), 1)

    def test_timeout_does_not_duplicate_or_leak(self):
        self.files[GOAL] = dict(file_id=CLIP)
        api.tg.side_effect = lambda *a, **kw: {"ok": False, "description": "timeout " + CLIP}
        self.assertFalse(self.notify())
        self.assertEqual([x[0][0] for x in api.tg.call_args_list], ["sendVideo"] * 2)
        self.assertFalse(api.replay_known(*GOAL))
        self.assertNotIn(CLIP, json.dumps([api.BOTLOG, api.load("delivery")]))

    def test_tolpar_goal_at_3959_during_intermission(self):
        # МХЛ 19.12, счёт и секунды по протоколу. Порядок ответов источников моделируется.
        day = "2026-12-19"
        rec = dict(home=False, kickoff=api.ko_at(day, "11:00"), o="Мамонты Югры")
        dkey = day + "t-tolpar"
        self.subs.clear()
        self.subs["101"] = dict(on=True, events_tolpar=["goal"])
        api.load("sent")[dkey] = dict(kick=True, p=2, fin=False, goals=["1:0", "1:1", "2:1", "3:1", "4:1"])
        goals = []
        for t, h, a, who in [(441, 1, 0, "Каравдин"), (1269, 1, 1, "Карасёв"), (1936, 2, 1, "Попов"),
                             (2165, 3, 1, "Андриевский"), (2235, 4, 1, "Старостин"),
                             (2399, 4, 2, "Михаил Дегтярёв"), (2423, 4, 3, "Ярослав Ахметов")]:
            away = a > (goals[-1]["a"] if goals else 0)
            goals.append(dict(t=t, h=h, a=a, who=who, home=not away, ast=[], team="Толпар" if away else rec["o"]))
        def tick(sec, official, reserve, phase="перерыв"):
            def board(n):
                return api.board_state(phase, 4, n, 2)
            on = dict(comp={"A": [], "B": []}, goals=goals[:4+official], pens=[], board=board(official))
            reads.return_value = {"лига": on, "СЭ": (rec, dict(board(reserve), goals=goals[:4+reserve])),
                                  "LiveSport": board(reserve)}
            api.team_tick("tolpar", rec["kickoff"]+4700+sec)

        with patch.object(api, "TL", {"tolpar": {}}), patch.object(api, "sal_priority", return_value=False), \
                patch.object(api, "team_live_day", return_value=(day, None)), \
                patch.object(api, "season_team", return_value={day: rec}), \
                patch.object(api, "read_sources") as reads, patch.object(api, "farm_tg_lineup", return_value=[]):
            tick(0, 2, 2)
            original = api.load("goal_notices")["tolpar|" + day + "|2|4"]["sent"]
            for sec in (15, 45, 89):
                tick(sec, 2, 1)
            tick(100, 1, 1)
            api._cache.pop("sent")
            api.TL["tolpar"].clear()
            tick(115, 1, 1)
            after_restart = api.TL["tolpar"].get("us")
            tick(135, 2, 2)
            goals[5]["ast"] = ["Уточнение"]
            tick(145, 2, 2)
            tick(1100, 3, 3, "3-й период")
            sent = [x["text"].splitlines()[1] for method, x in self.calls if method=="sendMessage"]
            self.assertEqual(sent, ["Мамонты Югры 4:2 Толпар", "Мамонты Югры 4:3 Толпар"])
            self.assertEqual(after_restart, 2)
            self.assertEqual(original, api.load("goal_notices")["tolpar|" + day + "|2|4"]["sent"])
            self.assertEqual(self.methods().count("editMessageText"), 1)

    def test_toros_real_review_then_old_snapshot_then_new_goal(self):
        day, key = "2026-12-19", "toros"
        rec = dict(home=True, kickoff=api.ko_at(day, "11:00"), o="Молот")
        sk = day + "t-" + key
        self.subs.clear()
        self.subs["101"] = dict(on=True, events_toros=["goal"])
        api.save("subs")
        api.load("sent")[sk] = dict(kick=True, p=1, fin=False, goals=[])

        def tick(sec, clock):
            goals = [dict(t=clock, h=1, a=0, home=True, team="Торос", who="Иванов", ast=[])] if clock else []
            board = api.board_state("1-й период", len(goals), 0)
            on = dict(comp={"A": [], "B": []}, goals=goals, pens=[], board=board)
            reads.return_value = {"лига": on, "СЭ": (rec, dict(board, goals=goals, score_only=False))}
            api.team_tick(key, rec["kickoff"] + sec)

        with patch.object(api, "TL", {key: {}}), patch.object(api, "sal_priority", return_value=False), \
                patch.object(api, "team_live_day", return_value=(day, None)), \
                patch.object(api, "season_team", return_value={day: rec}), \
                patch.object(api, "read_sources") as reads, patch.object(api, "farm_tg_lineup", return_value=[]):
            tick(85, 73)
            tick(90, 0)
            tick(105, 0)
            self.assertEqual(self.methods(), ["sendMessage"])
            tick(125, 0)
            tick(137, 0)
            api._cache.clear()
            api.TL[key].clear()
            tick(160, 73)
            tick(172, 74)
            self.assertEqual(api.TL[key]["us"], 0)
            tick(235, 191)
            tick(245, 191)
            texts = [payload["text"] for method, payload in self.calls if method == "sendMessage"]
            self.assertEqual(len(texts), 3)
            self.assertIn("1:13", texts[0])
            self.assertIn("Исправление счёта", texts[1])
            self.assertIn("3:11", texts[2])

    def test_salavat_away_cancellation_and_new_goal(self):
        self.files[GOAL] = dict(file_id=CLIP)
        se = dict(period=1, goals=[(89, "Сучков", 0, 1)], state={"code": "live"})
        with patch.object(api, "calendar", return_value={DAY: dict(HOME, home=False)}), \
                patch.object(api, "read_sources", return_value={"СЭ": se}):
            api.live_tick(KO + 100)
            self.assertEqual(self.methods().count("sendVideo"), 2)
            api.live_tick(KO + 115)
            self.assertEqual(self.methods().count("sendVideo"), 2)
            self.calls.clear()
            se["goals"] = []
            api.read_sources.return_value["КХЛ"] = dict(period=1, code="1st-period", h=0, a=0, goals=[], pens=[], snapshots={})
            api.live_tick(KO + 130)
            self.assertTrue(api.replay_known(*GOAL))
            api.live_tick(KO + 180)
            self.assertNotIn(GOAL, self.files)
            self.assertFalse(api.replay_known(*GOAL))
            self.assertFalse(api.load("sent")[DAY + "live"]["pend"])
            self.assertTrue(any("отменён" in x.get("text", "") for _, x in self.calls))
            edits = [x for name, x in self.calls if name == "editMessageReplyMarkup"]
            self.assertEqual([x["chat_id"] for x in edits], [101])
            self.assertNotIn("#replay-", str(edits[0]["reply_markup"]))
            self.calls.clear()
            api.read_sources.return_value.pop("КХЛ")
            se["goals"] = [(89, "Сучков", 0, 1)]
            api.live_tick(KO + 205)
            self.assertEqual(self.methods(), [])
            self.assertEqual(api.LIVE["us"], 0)
            se["goals"] = [(190, "Сучков", 0, 1)]
            api.live_tick(KO + 240)
            self.assertEqual(self.methods(), ["sendMessage"] * 2)

    def test_opponent_equalizer_late_replay_edits_only_the_original_goal(self):
        # При 1:1 сторону определяет событие, а не сам счёт. Первый гол уже с видео.
        equalizer = ("sal", DAY, 1, 1)
        self.files[GOAL] = dict(file_id=CLIP)
        se = dict(period=1, goals=[], state={"code": "live"})
        with patch.object(api, "calendar", return_value={DAY: HOME}), \
                patch.object(api, "read_sources", return_value={"СЭ": se}):
            api.live_tick(KO + 10)
            self.calls.clear()
            se["goals"].append((89, "Сучков", 1, 0))
            api.live_tick(KO + 95)
            se["goals"].append((191, "Подшивалов", 1, 1))
            api.live_tick(KO + 200)
            self.assertEqual(self.methods(), ["sendVideo"] * 2 + ["sendMessage"] * 2)
            self.assertEqual(api.replay_target(101, 1), GOAL)
            self.assertEqual(api.replay_target(101, 3), equalizer)
            self.assertEqual([r["mine"] for r in api.LIVE["goals"]], [True, False])
            recipients = {}
            for mid, (_, msg) in enumerate(self.calls[2:], 3):
                self.assertTrue(msg["disable_notification"])
                self.assertIn("Гол Северсталь", msg["text"])
                self.assertIn("Салават Юлаев 1:1 Северсталь", msg["text"])
                recipients[(msg["chat_id"], mid)] = msg["reply_markup"]
            self.assertEqual(set(recipients), {(101, 3), (-1, 4)})
            self.files[equalizer] = dict(file_id="opponent-video")
            self.assertEqual(api.replay_attached(*equalizer), 2)
            self.assertEqual(api.replay_attached(*equalizer), 0)
            with patch.object(api, "sr_assists", side_effect=lambda d, g, t, who: ["Веряев"] if t == 191 else []):
                api.live_tick(KO + 225)
        self.assertEqual(self.methods()[4:], ["editMessageMedia"] * 2 + ["editMessageCaption"] * 2)
        for method, msg in self.calls[4:]:
            self.assertEqual(msg["reply_markup"], recipients[(msg["chat_id"], msg["message_id"])])
            if method == "editMessageMedia":
                self.assertEqual(msg["media"]["media"], "opponent-video")
                self.assertIn("Подшивалов", msg["media"]["caption"])
            else:
                self.assertIn("Подшивалов (Веряев)", msg["caption"])

    def test_opponent_away_ready_replay_and_revocation(self):
        # Хозяева забили «Салавату». На табло 1:0, в команде владельца 0:1.
        conceded = ("sal", DAY, 0, 1)
        self.files[GOAL] = dict(file_id=CLIP)
        self.files[conceded] = dict(file_id="opponent-video")
        se = dict(period=1, goals=[], state={"code": "live"})
        with patch.object(api, "calendar", return_value={DAY: dict(HOME, home=False)}), \
                patch.object(api, "read_sources", return_value={"СЭ": se}):
            api.live_tick(KO + 10)
            self.calls.clear()
            se["goals"].append((90, "Подшивалов", 1, 0))
            api.live_tick(KO + 100)
            self.assertEqual(self.methods(), ["sendVideo"] * 2)
            self.assertEqual([p["chat_id"] for _, p in self.calls], [101, -1])
            for _, p in self.calls:
                self.assertTrue(p["disable_notification"])
                self.assertEqual(p["video"], "opponent-video")
                self.assertIn("Северсталь 1:0 Салават Юлаев", p["caption"])
                self.assertIn("Подшивалов", p["caption"])
            self.assertEqual(api.replay_target(101, 1), conceded)
            self.assertIn("#replay-" + DAY + "-0-1", str(self.calls[0][1]["reply_markup"]))
            self.assertNotIn("web_app", str(self.calls[1][1]["reply_markup"]))
            self.assertIn("web_app", self.buttons()[0])
            self.assertIn("url", self.buttons()[1])
            se["goals"].clear()
            api.read_sources.return_value["КХЛ"] = dict(period=1, code="1st-period", h=0, a=0, goals=[], pens=[], snapshots={})
            api.live_tick(KO + 130)
            api.live_tick(KO + 180)
            self.assertNotIn(conceded, self.files)
            self.assertIn(GOAL, self.files)
            self.assertIsNone(api.replay_target(101, 1))
            api.read_sources.return_value.pop("КХЛ")
            se["goals"].append((201, "Грегуар", 1, 0))
            api.live_tick(KO + 220)
            self.assertEqual(self.methods()[-2:], ["sendMessage"] * 2)
            self.assertIn("Грегуар", self.calls[-1][1]["text"])
            self.assertEqual(self.methods().count("sendVideo"), 2)

    def test_scoreboard_details_and_sports(self):
        self.files[GOAL] = dict(file_id=CLIP)
        self.notify()
        api.load("sent")[DAY + "live"] = dict(reserve_total=1)
        with patch.object(api, "sr_match_id", return_value="1"), patch.object(api, "fetch", return_value=""), \
                patch.object(api, "parse_goals", return_value=[(89, "Сучков", ["Жаровский"])]):
            api.sr_goals_tick(DAY, HOME, KO + 110)
            api.sr_goals_tick(DAY, HOME, KO + 130)
        self.assertEqual(self.methods(), ["sendVideo"] * 2 + ["editMessageCaption"] * 2)
        self.assertIn("Жаровский", self.calls[-1][1]["caption"])

    def test_farm_priority_and_national(self):
        self.files[("nat", DAY, 1, 0)] = dict(file_id=CLIP)
        self.subs["102"]["m_nat"] = "off"
        st = dict(goals=[], fin=False)
        goal = dict(t=89, p=1, who="Сучков", home=True, h=1, a=0, ast=[])
        se = dict(h=1, a=0, goals=[goal], pens=[])
        api.nat_events("nat", HOME, se, st, KO + 110, False)
        goal["ast"] = ["Жаровский"]
        api.nat_events("nat", HOME, se, st, KO + 130, False)
        self.assertEqual(self.methods(), [])
        self.assertFalse(api.replay_known("nat", DAY, 1, 0))
        self.calls.clear()
        st = dict(goals=[], fin=False, wait={})
        on = dict(goals=[dict(goal, team="Торос")])
        api.farm_events("toros", DAY, HOME, se, on, st, KO + 130, False, KO)
        self.assertEqual(self.methods(), ["sendMessage"])
        self.assertEqual(self.calls[0][1]["chat_id"], 101)
        self.files[("toros", DAY, 1, 0)] = dict(file_id=CLIP)
        with patch.object(api, "sal_priority", return_value=True):
            self.assertEqual(api.replay_attached("toros", DAY, 1, 0), 0)
        with patch.object(api, "sal_priority", return_value=False):
            self.assertEqual(api.replay_attached("toros", DAY, 1, 0), 1)
        on["goals"][0]["ast"] = ["Алексеев", "Жаровский"]
        api.farm_events("toros", DAY, HOME, se, on, st, KO + 150, False, KO)
        self.assertEqual(self.methods(), ["sendMessage", "editMessageMedia", "editMessageCaption"])
        self.assertIn("Алексеев", self.calls[-1][1]["caption"])
        self.assertIn("#chat-toros-" + DAY, self.buttons()[-1]["web_app"]["url"])

    def test_visitor_goal_in_farm_match_does_not_override_salavat_priority(self):
        score = (DAY, 0, 1)
        state = dict(goals=[], fin=False, wait={})
        se = dict(h=0, a=1, period=1)
        on = dict(goals=[dict(t=89, h=0, a=1, team="Соперник", who="Иванов", ast=[])])
        api.farm_events("toros", DAY, HOME, se, on, state, KO + 100, False, KO)
        self.assertEqual(self.methods(), ["sendMessage"])
        self.assertTrue(self.calls[0][1]["disable_notification"])
        self.assertEqual(api.replay_target(101, 1), ("toros", *score))
        self.files[("sal", *score)] = dict(file_id=CLIP)
        self.files[("toros", *score)] = dict(file_id="toros-opponent")
        with patch.object(api, "sal_priority", return_value=True):
            self.assertEqual(api.replay_attached("toros", *score), 0)
        self.assertEqual(self.methods(), ["sendMessage"])
        with patch.object(api, "sal_priority", return_value=False):
            self.assertEqual(api.replay_attached("toros", *score), 1)
        self.assertEqual(self.methods(), ["sendMessage", "editMessageMedia"])
        self.assertEqual(self.calls[-1][1]["media"]["media"], "toros-opponent")
        self.assertEqual(self.buttons()[0], self.buttons()[1])

    def test_tolpar_away_video_before_author_and_corrected_score(self):
        self.subs["102"]["m_tolpar"] = "off"
        target = ("tolpar", DAY, 1, 0)
        self.files[target] = dict(file_id=CLIP)
        self.files[GOAL] = dict(file_id="other-team")
        st = dict(goals=[], fin=False, wait={})
        se = dict(h=0, a=1, period=1)
        on = dict(goals=[dict(t=89, h=0, a=1, team="Толпар", who="", ast=[])])
        rec = dict(HOME, home=False)
        with patch.object(api, "chan_goals", return_value={}):
            api.farm_events("tolpar", DAY, rec, se, on, st, KO + 110, False, KO)
            on["goals"][0]["who"] = "Иванов"
            api.farm_events("tolpar", DAY, rec, se, on, st, KO + 125, False, KO)
        self.assertEqual(self.methods(), ["sendVideo", "editMessageCaption"])
        self.assertIn("Иванов", self.calls[-1][1]["caption"])
        self.assertEqual(api.replay_target(101, 1), target)
        api._score_correction("tolpar", DAY, st, False, 0, 0)
        self.assertNotIn(target, self.files)
        self.assertIn(GOAL, self.files)
        self.assertIsNone(api.replay_target(101, 1))
        self.assertFalse(st["goals"] or st["gm"])
        self.files[target] = dict(file_id="silent-farm-video")
        api._score_correction("tolpar", DAY, {"goals": [], "last_score": [1, 0]}, False, 0, 0)
        self.assertNotIn(target, self.files)


if __name__ == "__main__":
    unittest.main()
