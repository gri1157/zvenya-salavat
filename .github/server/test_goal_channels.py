"""Дерби 16.12.2026. Подписи сокращены, видео и адреса заменены тестовыми данными."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import goal_channels as channels


KICK = 1797438600
SAL, KAZ = "hcsu61", "hc_akbars"
URL = "https://cdn4.telesco.pe/file/clip.mp4?token=" + "x" * 25
# Счёт хозяева:гости, секунда матча, автор, отступ уведомления от старта, пост, время и подпись.
ROWS = [
    ("1:0", 210, "Артём Галимов", 478, 43672, 320, "4’ ГОООООЛ! 1:0! ЭТО ГАЛИМОВ!"),
    ("1:1", 379, "Данил Алалыкин", 779, 43308, 770, "Данил Алалыкин сравнивает"),
    ("2:1", 442, "Равиль Якупов", 961, 43674, 820, "8’ ГОООООЛ! 2:1! Якупов забил!"),
    ("2:2", 1224, "Девин Броссо", 3481, 43316, 3745, "Девин Броссо переправляет шайбу в ворота"),
    ("2:3", 1765, "Александр Жаровский", 4319, 43319, 4640, "Александр Жаровский и его заброшенная шайба"),
    ("3:3", 1921, "Евгений Дадонов", 4619, 43678, 4530, "33’ ГООООЛ! Первая шайба Дадонова! 3:3!"),
    ("4:3", 2445, "Денис Зернов", 6779, 43680, 6450, "41’ ГОООООЛ! 4:3! Зернов в большинстве!"),
    ("4:4", 2479, "Егор Сучков", 6658, 43322, 6634, "ЕГОР СУЧКОВ ПЕРВЫЙ НА ДОБИВАНИИ! 4:4"),
    ("5:4", 3103, "Митчелл Миллер", 7739, 43682, 7510, "52’ ГОООООЛ! 5:4! Миллер в большинстве!"),
    ("6:4", 3258, "Денис Зернов", 7979, 43683, 7848, "55’ ГООООООЛ! 6:4! Дубль Зернова!"),
    ("6:5", 3457, "Мэттью Маджио", 8338, 43326, 8320, "МЭТТЬЮ МАДЖИО ОТЫГРЫВАЕТ ОДНУ ШАЙБУ"),
]


def live(n=11):
    goals = []
    us = 0
    for score, sec, who, at, *_ in ROWS[:n]:
        theirs, ours = map(int, score.split(":"))
        goals.append(dict(us=ours, them=theirs, mine=ours > us, who=who, t=sec, at=KICK + at))
        us = ours
    return dict(on=True, o="Ак Барс", home=False, d="2026-12-16", kickoff=KICK, goals=goals,
                us=us, them=theirs)


def post(club, number, offset, caption, url=URL, extra=""):
    time = datetime.fromtimestamp(KICK + offset, timezone.utc).isoformat()
    return (f'<div class="tgme_widget_message_wrap"><div data-post="{club}/{number}" {extra}>'
            f'<video src="{url}"></video><time class="message_video_duration">0:18</time>'
            f'<div class="tgme_widget_message_text js-message_text">{caption}</div>'
            f'<time datetime="{time}"></time></div></div>')


class GoalChannels(unittest.TestCase):
    def setUp(self):
        guard = patch.object(channels.urllib.request, "build_opener", side_effect=AssertionError("network"))
        self.network = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.network.assert_not_called)

    def find(self, data, page, names=(SAL, KAZ)):
        with patch.object(channels, "_page", side_effect=lambda c, b: "" if b else page):
            return channels.find(data, names)

    def test_all_eleven_and_dedup(self):
        pages = {}
        for i, (_, _, _, _, number, offset, caption) in enumerate(ROWS):
            c = SAL if number < 43500 else KAZ
            key = c, None if i >= 4 else (43319 if c == SAL else 43678)
            pages[key] = pages.get(key, "") + post(c, number, offset, caption, URL.replace("clip", str(number)))
        pages[SAL, None] += post(SAL, 43327, 8710, "Мэттью Маджио и его заброшенная шайба")
        pages[SAL, None] += post(SAL, 43324, 7400, "Голевой момент, Егор Сучков отдал пас")
        with patch.object(channels, "_page", side_effect=lambda c, b: pages.get((c, b), "")):
            result = channels.find(live(), {SAL, KAZ})
        self.assertEqual([p["post"] for p in result], [r[4] for r in ROWS])
        self.assertEqual([p["channel"] for p in result].count(SAL), 5)
        for g, p in zip(live()["goals"], result):
            for k in ("t", "us", "them", "who"):
                self.assertEqual(g[k], p[k])
            self.assertTrue(channels.valid_url(p["url"]))

    def test_unknown_source_and_wrong_team_no_request(self):
        for names in ({}, set(), {"not_official"}, "hcsu61", None):
            self.assertEqual(channels.find(live(), names), [])
        self.assertEqual(channels.find(dict(live(), o="Сочи"), {KAZ}), [])
        self.assertFalse(self.find(live(), post(KAZ, 1, 320, "Гол Галимов 1:0"), {SAL}))
        self.assertFalse(self.find(live(), post(SAL, 1, 320, "Гол Галимов 1:0")))

    def test_mismatch_or_ads(self):
        for caption in ("Гол Галимов 0:1", "Гол Галимов 2:0", "Гол Галимов 1:0, 2:0",
                        "Гол Галимов 1:0 Реклама", "Галимов записал специальный гол-сонг!", "Гол Галимова на кубе", "Момент Галимова", "Гол отменён! Галимов 1:0",
                        "Гол Галимов 1:0, erid:111", "5’ Гол Галимов 1:0", "Гол Иванов 1:0"):
            self.assertEqual(self.find(live(), post(KAZ, 1, 320, caption)), [], caption)

    def test_protected_deleted_or_external_media(self):
        for extra in ("data-protected", 'class="tgme_widget_message_forwarded_from"',
                      'class="deleted"', "data-noforwards", 'class="protected_content"'):
            self.assertFalse(self.find(live(), post(KAZ, 1, 320, "Гол Галимов 1:0", extra=extra)))
        raw = post(KAZ, 1, 320, "Гол Галимов 1:0")
        self.assertFalse(self.find(live(), raw.replace("message_wrap", "message_wrap protected")))
        for url in (URL.replace("https:", "http:"), URL.replace("cdn4", "localhost"), URL.replace("pe/", "pe.other/"),
                    URL.replace("pe/", "pe@evil.ru/"), URL.replace("file/", "file/../"), URL + "#anchor", "", None):
            self.assertFalse(channels.valid_url(url))
            self.assertEqual(self.find(live(), post(KAZ, 1, 320, "Гол Галимов 1:0", url)), [])
        self.assertFalse(self.find(live(), raw.replace("<video", "<video loop")))
        self.assertFalse(self.find(live(), raw.replace("<video", '<video src="other"></video><video')))
        self.assertEqual(len(self.find(live(), raw.replace("<video", f'<video src="{URL}"></video><video'))), 1)

    def test_time_and_author(self):
        for stamp in (-86400, -3, 59, 2000, 86400):
            self.assertFalse(self.find(live(), post(KAZ, 1, stamp, "Гол Галимов 1:0")))
        data = live()
        data["goals"][-1]["who"] = "Маджо М."
        self.assertEqual(len(self.find(data, post(SAL, 1, 8340, "Гол! Мэттью Маджио 6:5"))), 1)
        self.assertFalse(self.find(data, post(KAZ, 1, 7600, "Гол! Денис Зернов")))
        self.assertEqual(len(self.find(data, post(KAZ, 1, 7600, "Гол! Денис Зернов 4:3"))), 1)
        self.assertFalse(self.find(data, post(KAZ, 1, 7600, "Гол! Денис Зернов 3:4")))

    def test_not_started_cancelled_inconsistent(self):
        wrong = live()
        wrong["goals"][4]["mine"] = False
        for data in [None, {}, dict(live(), d="2026-12-15"), dict(live(), cancelled=True), dict(live(), kept=True),
                     dict(live(), on=False), dict(live(), us=2), dict(live(), goals=[]), wrong]:
            self.assertFalse(channels.find(data, {SAL, KAZ}))

    def test_outage_of_one_channel(self):
        def read(channel, before):
            if channel == SAL:
                raise TimeoutError
            return "" if before else post(KAZ, 3, 320, "Гол Галимов 1:0")
        with patch.object(channels, "_page", side_effect=read):
            self.assertEqual([p["post"] for p in channels.find(live(), {SAL, KAZ})], [3])
        self.assertIsNone(channels._NoRedirect().redirect_request(None, None, 302, None, None, "https://other/"))


if __name__ == "__main__":
    unittest.main()
