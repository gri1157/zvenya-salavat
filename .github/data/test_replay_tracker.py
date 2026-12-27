"""Numerical checks on generated images. No weights, network, Telegram or match files."""
import unittest
from collections import Counter

import cv2 as cv
import numpy as np

import replay_tracker as tracker


class Motion(unittest.TestCase):
    def test_flow_puck_and_cut(self):
        def generate():
            for i in range(28):
                gray = 0 if i == 14 else 218
                image = np.full((468, 832, 3), gray, np.uint8)
                if i != 14:
                    for x, color in [(250+i, (104, 79, 19)), (420+i, (40, 25, 138))]:
                        cv.rectangle(image, (x-20, 130), (x+20, 217), color, -1)
                        for y in range(136, 211, 12):
                            cv.line(image, (x-16, y), (x+18, y+3), (221, 230, 229), 3)
                        cv.line(image, (x+10, 130), (x+10, 210), (22, 19, 91), 3)
                    if i < 11:
                        cv.circle(image, (291+6*i, 234), 2, (24, 24, 24), -1)
                yield i*40, image

        def detect(im):
            if im[0, 0, 0]:
                for x in (250, 420):
                    yield np.array([x, 175., 43, 90]), .95

        meta = dict(home=True, mine=True, roster=[[17], [20]], goalies=[[], []], at=1)
        result = tracker.analyse(generate(), meta, detect)
        rows = result['frames']
        self.assertEqual(len(rows), 28)
        self.assertFalse(rows[14][1])
        self.assertTrue(rows[5][1] and rows[23][1])
        self.assertFalse({r[0] for r in rows[5][1]} & {r[0] for r in rows[23][1]})
        hits = {ms: (x, y) for ms, points in rows for k, x, y in points if not k}
        self.assertGreaterEqual(len(hits), 5)
        for ms, (x,y) in hits.items():
            self.assertLess(ms, 440)
            self.assertLessEqual(abs(291+6*ms/40-x), 1)
            self.assertEqual(y, 234)

    def test_rosters_and_duplicates(self):
        meta = dict(home=False, roster=[[71, 88], [71]], goalies=[[], []])
        tracks = {i: dict(hits=5, size=24, kit=k, votes=Counter({n:count}))
                  for i,(k,n,count) in enumerate([(0,71,5),(1,71,4),(1,87,7),(0,55,1)])}
        sample = [(900, [(i,100+i*40,150) for i in tracks], [], None, set())]
        self.assertEqual(tracker.encode(sample, tracks, meta)['people'], [[1,71],[0,71],[0,0],[1,0]])
        tracks[2]['votes'] = Counter({71: 4})
        self.assertEqual(tracker.encode(sample, tracks, meta)['people'], [[1,71],[0,0],[0,0],[1,0]])

    def test_only_confirmed_net_and_unique_goalie(self):
        image = np.full((468, 832, 3), 226, np.uint8)
        cv.line(image, (166, 140), (166, 206), (28,35,152), 3)
        self.assertIsNone(tracker.goalmouth(image))
        cv.line(image, (242, 126), (242, 192), (28,35,152), 3)
        cv.line(image, (166, 140), (242, 126), (28,35,152), 3)
        net = tracker.goalmouth(image)
        self.assertIsNotNone(net)
        t = dict(box=(221,171,55,84), kit=1)
        tracker.goalie_vote({1:t}, net, 1)
        self.assertEqual(t['net'], 1)
        tracker.goalie_vote({1:t, 2:dict(t)}, net, 1)
        self.assertEqual(t['net'], 1)

    def test_static_speck_and_pan(self):
        for speed, pan in [(0, 0), (7, 7)]:
            frames = [[40*i, [], [(230+speed*i, 205, 183)], (pan,0), set()] for i in range(14)]
            tracker.link_puck(frames)
            self.assertFalse(any(row[-1] for row in frames))


if __name__ == '__main__':
    unittest.main()
