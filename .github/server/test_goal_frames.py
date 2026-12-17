"""Частота кадров MP4 для Pro. Дорожки без сети, реальных видео и Telegram."""
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import goal_media as media


def box(tag, content):
    return struct.pack(">I4s", len(content)+8, tag) + content


def words(*numbers):
    return struct.pack(">" + "I"*len(numbers), *numbers)


def track(scale=25000, delta=1000, count=4, runs=None, kind=b"vide", ctts=None, shift=0):
    header = box(b"mdhd", words(0, 0, 0, scale, delta*count))
    handler = box(b"hdlr", words(0, 0) + kind)
    edits = box(b"edts", box(b"elst", words(0, 1, 160, shift, 65536))) if shift else b""
    table = box(b"stts", words(0, *(runs or [1, count, delta]))) + box(b"stsz", words(0, 10, count))
    if ctts is not None:
        table += box(b"ctts", words(0, len(ctts), *(k for n in ctts for k in (1, n))))
    return box(b"trak", edits + box(b"mdia", header + handler + box(b"minf", box(b"stbl", table))))


class GoalFrames(unittest.TestCase):
    def read(self, tracks, duration=.16):
        with tempfile.TemporaryDirectory() as tmp:
            clip = "a"*32
            path = Path(tmp) / "goal-media"
            path.mkdir()
            data = box(b"mdat", bytes(50)) + box(b"moov", tracks)
            (path / (clip+".mp4")).write_bytes(data)
            item = dict(id=clip, size=len(data), duration=duration)
            api = SimpleNamespace(DATA=tmp, LOCK=threading.Lock(), load=lambda _: {"test": item})
            return media.manual_review(api, clip)

    def test_audio_first_and_fractional_rate(self):
        data = self.read(track(kind=b"soun")+track(30000, 1001), .13347)
        self.assertEqual(data["frame_count"], 4)
        self.assertAlmostEqual(data["fps"], 30000/1001)
        self.assertTrue(data["manual"])

    def test_reordered_frames(self):
        self.assertEqual(self.read(track(ctts=[2000, 4000, 1000, 1000], shift=2000)),
                         dict(manual=True, fps=25.0, frame_count=4))

    def test_unknown_or_irregular(self):
        for data in (b"", b"bad", track(kind=b"soun"), track()+track(), track(delta=0),
                     track(runs=[2, 2, 900, 2, 1100]), track(shift=500),
                     track(ctts=[0, 0, 0, 300]), track(ctts=[0, 0, 1000, 0]), track()+box(b"mvex", b"")):
            with self.subTest(size=len(data)):
                self.assertEqual(self.read(data), {"manual": True})
        self.assertEqual(self.read(track(), 1), {"manual": True})


if __name__ == "__main__":
    unittest.main()
