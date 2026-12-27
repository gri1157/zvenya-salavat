"""First broadcast angle, 832×468. Input via pipe only. No files, network or bot."""
import base64
import json
import math
import sys
from collections import Counter

if __name__ == '__main__':
    sys.path.insert(0, sys.argv[1])

import cv2 as cv
import numpy as np

cv.setNumThreads(1)


class Detector:
    """YOLOX-tiny, COCO person class. No tracking IDs or jersey labels in COCO."""
    def __init__(self, weights):
        self.net = cv.dnn.readNetFromONNX(weights)
        self.grid, self.stride = [], []
        for stride in (8, 16, 32):
            n = 416 // stride
            self.grid.extend(np.mgrid[:n, :n][::-1].reshape(2, -1).T)
            self.stride.extend([stride * 2] * n * n)
        self.stride = np.float32(self.stride)[:, None]
        self.canvas = np.full((416, 416, 3), 114, np.uint8)

    def __call__(self, image):
        self.canvas[:234] = cv.resize(image, (416, 234))
        self.net.setInput(cv.dnn.blobFromImage(self.canvas))
        pred = self.net.forward()[0]
        scores = pred[:, 4] * pred[:, 5]
        xy = (pred[:, :2] + self.grid) * self.stride
        wh = np.exp(pred[:, 2:4]) * self.stride
        indices = cv.dnn.NMSBoxes(np.c_[xy - wh / 2, wh].tolist(), scores.tolist(), .18, .42)
        for i in indices:
            x, y = xy[i]
            w, h = wh[i]
            if 62 < y < 389 and 34 < h < 165 and .23 < w / h < 1.42 and 10 < x < 822:
                yield np.array([x, y, w, h]), scores[i]


def patch(image, box, top, bottom, width):
    x, y, w, h = box
    return image[max(0, int(y + top*h)):int(y + bottom*h), max(0, int(x - width*w)):int(x + width*w)]


def uniform(hsv, box, home):
    # Exclude black and white officials and spectators. A light sweater has
    # a pale upper torso/helmet, even when the pants are the team's colour.
    kit = patch(hsv, box, -.4, .35, .41)
    hue, sat, value = cv.split(kit)
    dyed = (sat > 73) & (value > 44)
    blue = dyed & (hue > 37) & (hue < 135)
    dark = np.mean(value < 132)
    white = np.mean((sat < 64) & (value > 156))
    green = np.mean((hue > 39) & (hue < 95) & (sat > 54) & (value > 54))
    red = np.mean(dyed & ((hue < 16) | (hue > 160)))
    if box[1] < 105 and dark > .60:
        return
    if not home and green > .026 and white > .27 and red < .06:
        return 1
    if not home and red > .13 and dark > .23:
        return 0
    if dyed.mean() < .075:
        return
    if home and blue.mean() > .15 and dark > .33 and blue.mean() > dyed.mean()*.58:
        return 0
    if dark < .30 and white > .36 or white > .47 and dark < .36:
        return 1
    if dark > .42 and white < .34 and dyed.mean() > .20:
        return 0


def goalmouth(image):
    # Two near-vertical red posts and their connecting crossbar. No relation
    # between a skater and a goalie is inferred from screen order alone.
    b, g, r = cv.split(image.astype(np.int16))
    m = np.uint8((r > g+14) & (r > b+12) & (g < 145))*255
    m[:85] = m[350:] = 0
    m = cv.morphologyEx(m, cv.MORPH_CLOSE, np.ones((5, 1),np.uint8))
    lines = cv.HoughLinesP(m, 1, np.pi/180, 31, minLineLength=31, maxLineGap=5)
    if lines is None:
        return
    posts = [(int(x+u)//2, int(min(y,v)), int(abs(v-y))) for [[x,y,u,v]] in lines
             if abs(x-u) <= 5 and abs(y-v) < 110]
    for x,y,h in posts:
        for u,v,k in posts:
            w = u-x
            if not (39 < w < 130 and .72*max(h,k) < w < 2*min(h,k) and abs(y-v) < .54*w):
                continue
            if m[max(0,y):y+h,max(0,x-6):x+7].mean() > 123 or m[v:v+k,max(0,u-6):u+7].mean() > 123:
                continue
            top = np.linspace(y,v,w).astype(int)
            if np.mean(np.max([m[top+dy, x:u] for dy in range(-10, 6)], axis=0) > 0) > .56:
                return (x+u)/2, (y+v+max(h,k))/2, w


def goalie_vote(active, goal, defending):
    if not goal:
        return
    u,v,width = goal
    near = []
    for key,t in active.items():
        x,y,w,h = t['box']
        d = math.hypot((x-u)/width, (y-v)/width)
        if t['kit'] == defending and d < 1.28 and .56*width < h < 1.6*width and w > .43*h:
            near.append((d,key))
    near.sort()
    if near and (len(near) == 1 or near[0][0]+.35 < near[1][0]):
        track = active[near[0][1]]
        track['net'] = track.get('net',0)+1


def digits():
    # Printed jersey shapes. Test the full alphabet before consulting the roster.
    shapes, labels = [], []
    for n in range(10):
        for font in (cv.FONT_HERSHEY_SIMPLEX, cv.FONT_HERSHEY_DUPLEX, cv.FONT_HERSHEY_PLAIN):
            for width in (2, 4, 6):
                a = np.zeros((80, 80), np.uint8)
                cv.putText(a, str(n), (5, 65), font, 2.2 if font != 1 else 4.5, 255, width)
                x, y, w, h = cv.boundingRect(a)
                for d in (-.14, 0, .14):
                    b = cv.warpAffine(a, np.float32([[1, d, -d*(y+h/2)], [0, 1, 0]]), (80, 80))
                    bx, by, bw, bh = cv.boundingRect(b)
                    shapes.append(cv.resize(b[by:by+bh, bx:bx+bw], (12, 20), interpolation=cv.INTER_AREA))
                    labels.append(n)
    values = np.float32(shapes).reshape(len(labels), -1)
    return values / np.linalg.norm(values, axis=1, keepdims=True)


TEMPLATES = digits()


def read_number(gray, box, light):
    region = patch(gray, box, -.34, .13, .43)
    if region.size < 300:
        return
    region = cv.resize(region, None, fx=2, fy=2, interpolation=cv.INTER_CUBIC)
    if light:
        region = 255-region
    if region.max() - region.min() < 85:
        return
    votes = Counter()
    for threshold in (113,135,155):
        binary = cv.inRange(region, threshold, 255)
        n = read_components(binary)
        if n:
            votes[n] += 1
    if len(votes) == 1:
        return next(iter(votes))


def read_components(binary):
    height, width = binary.shape
    candidates = []
    for x, y, w, h, area in cv.connectedComponentsWithStats(binary)[2][1:]:
        if not (.19*height < h < .79*height and .11*h < w < .94*h and area > .19*h*w):
            continue
        if not (x and y and x+w < width and y+h < height):
            continue
        sample = cv.resize(binary[y:y+h, x:x+w], (12, 20), interpolation=cv.INTER_AREA)
        v = np.float32(sample).ravel()
        scores = (TEMPLATES @ (v / np.linalg.norm(v))).reshape(10, -1).max(axis=1)
        n = int(scores.argmax())
        if w/h < .36 and area > .51*h*w:
            candidates.append((x, y, w, h, 1))
        elif scores[n] > .80 and scores[n] - np.partition(scores, -2)[-2] > .016:
            candidates.append((x, y, w, h, n))
    candidates.sort()
    if len(candidates) == 1:
        x, y, w, h, n = candidates[0]
        if h > .4*height and abs(x + w/2 - width/2) < width*.10:
            return n
    if len(candidates) == 2:
        (x, y, w, h, a), (u, v, _, k, b) = candidates
        if a and abs(y-v) < h*.39 and abs(h-k) < h*.37 and -.12*h <= u-x-w <= .4*h:
            return 10*a+b


def follow_tracks(prev, gray, active):
    """Independent forward/backward Lucas–Kanade check on each sweater."""
    points, groups = [], []
    for key, track in active.items():
        x, y, w, h = track['box']
        groups.append(key)
        points.extend((x+i*w, y+j*h) for j in (-.3, -.12, .06) for i in (-.21, 0, .21))
    if not points:
        return
    p = np.float32(points)
    opts = dict(winSize=(13, 13), maxLevel=2)
    q, good, error = cv.calcOpticalFlowPyrLK(prev, gray, p, None, **opts)
    back, valid, _ = cv.calcOpticalFlowPyrLK(gray, prev, q, None, **opts)
    keep = (good & valid).ravel().astype(bool) & (error.ravel() < 27) & (np.linalg.norm(back-p, axis=1) < 1.7)
    for i, key in enumerate(groups):
        section = slice(i*9, i*9+9)
        d = (q[section]-p[section])[keep[section]]
        if len(d) < 4:
            del active[key]
            continue
        shift = np.median(d, axis=0)
        if np.linalg.norm(shift) > 65 or np.sum(np.linalg.norm(d-shift, axis=1) < 3.4) < 4:
            del active[key]
            continue
        active[key]['box'][:2] += shift


def associate(active, tracks, detections, ms):
    # A crowded, ambiguous crossing ends the identity instead of transferring a number.
    pairs = []
    for key, track in list(active.items()):
        x, y, w, h = track['box']
        for i, (box, conf, kit) in enumerate(detections):
            if kit is not None and kit != track['kit']:
                continue
            dist = math.hypot(x-box[0], y-box[1]) / h
            if dist < .41 and .56*h < box[3] < 1.65*h:
                pairs.append((dist+.15*abs(1-box[3]/h), key, i))
    matched, used = set(), set()
    for cost, key, i in sorted(pairs):
        if key in matched or i in used or key not in active:
            continue
        if any(j == i and k != key and k not in matched and abs(c-cost) < .09 for c, k, j in pairs):
            for _, k, j in pairs:
                if j == i and k not in matched:
                    active.pop(k, None)
            continue
        t = active[key]
        t['box'] = .45*t['box'] + .55*detections[i][0]
        t['last'] = ms
        t['hits'] += 1
        matched.add(key)
        used.add(i)
    for key in list(active):
        if ms-active[key]['last'] > 180:
            del active[key]
    for i, (box, conf, kit) in enumerate(detections):
        if i in used or kit is None or conf < .32:
            continue
        if any(math.dist(box[:2], t['box'][:2]) < box[3]*.37 for t in active.values()):
            continue
        key = len(tracks)
        tracks[key] = active[key] = dict(box=box, kit=kit, last=ms, first=ms, hits=1, votes=Counter(), size=0)


def puck_candidates(gray, boxes):
    # A compact dark component with a bright ring. Reject skate/leg clusters,
    # sticks, boards, scorebug and shot map before linking across frames.
    low = max(115, int(min((y+.18*h for x, y, w, h in boxes), default=105)))
    if low >= 404:
        return []
    ice = gray[low:413]
    bw = cv.inRange(ice, 0, 132)
    stats = cv.connectedComponentsWithStats(bw)[2][1:]
    candidates = []
    for x, y, w, h, area in stats[(stats[:, 2] >= 2) & (stats[:, 2] <= 9) &
                                  (stats[:, 3] <= 6) & (stats[:, 4] >= 3) & (stats[:, 4] <= 32)]:
        if w < h*.82 or area < w*h*.4 or x < 9 or y < 7 or x > 818 or (x > 656 and y+low > 300):
            continue
        outer = ice[y-5:y+h+5, x-5:x+w+5]
        minimum = int(ice[y:y+h, x:x+w].min())
        contrast = int(outer.mean())-minimum
        if contrast < 64 or (outer < 152).sum()-area > 13 or outer.mean() < 164:
            continue
        cx, cy = int(x+w//2), int(y+low+h//2)
        if any(abs(cx-u) < .60*a and abs(cy-v) < .61*b for u, v, a, b in boxes):
            continue
        near = min((math.hypot(cx-u, cy-(v+.44*b))/b for u, v, a, b in boxes), default=99)
        if .40 < near < 1.95:
            candidates.append((cx, cy, contrast))
    return sorted(candidates, key=lambda p: -p[2])[:8]


def link_puck(frames):
    # Require a short, consistent run with motion independent of the camera.
    paths = []
    for i, (ms, _, candidates, pan, _) in enumerate(frames):
        if i and ms-frames[i-1][0] > 65:
            paths = []
        new = []
        for x, y, contrast in candidates:
            best, distance = [], 1e6
            for path in paths:
                _, px, py, vx, vy, _ = path[-1]
                dx, dy = x-px-pan[0], y-py-pan[1]
                delta = math.hypot(dx-vx, dy-vy)
                if math.hypot(dx, dy) > 37:
                    continue
                if delta < distance and delta < (34 if len(path) == 1 else 10):
                    best, distance = path, delta
            if best:
                _, px, py, vx, vy, _ = best[-1]
                dx, dy = x-px-pan[0], y-py-pan[1]
                new.append(best+[(i, x, y, dx, dy, contrast)])
            else:
                new.append([(i, x, y, 0, 0, contrast)])
        paths = new
        for path in paths:
            if len(path) < 4:
                continue
            recent = path[-4:]
            dx, dy = (sum(p[j] for p in recent[1:]) for j in (3, 4))
            if math.hypot(dx, dy) < 5 or math.dist(recent[0][1:3], recent[-1][1:3]) < 3:
                continue
            if any(math.hypot(vx-dx/3, vy-dy/3) > 5 for _, _, _, vx, vy, _ in recent[1:]):
                continue
            if math.hypot(dx, dy) < 14 and len(path) < 6:
                continue
            if math.dist(recent[0][1:3], recent[-1][1:3]) > 99:
                continue
            for j, x, y, *_ in recent:
                frames[j][4].add((x, y))


def analyse(frames, meta, detect):
    active, tracks, chunks = {}, {}, []
    defender = int(meta['mine'])
    light = defender ^ int(not meta['home'])
    prev, last, refresh = None, -1000, -1000
    for ms, image in frames:
        gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
        if ms-last > 110 or cv.absdiff(gray[55:385:4, ::4], prev[55:385:4, ::4]).mean() > 55:
            chunks.append([])
            active.clear()
            refresh = -1000
        pan = (0, 0)
        if active:
            before = {k: t['box'][:2].copy() for k, t in active.items()}
            follow_tracks(prev, gray, active)
            if len(active) >= 3:
                pan = np.median([t['box'][:2]-before[k] for k, t in active.items()], axis=0)
        if ms-refresh >= 120:
            hsv = cv.cvtColor(image, cv.COLOR_BGR2HSV)
            associate(active, tracks, [(b, c, uniform(hsv, b, meta["home"])) for b, c in detect(image)], ms)
            if abs(ms-meta['at']*1000) < 2400 and len(meta['goalies'][defender]) == 1:
                goalie_vote(active, goalmouth(image), light)
            refresh = ms
        visible, boxes = [], []
        for key, t in list(active.items()):
            x, y, w, h = t['box']
            if not (5 < x < 826 and 55 < y < 400 and ms-t['last'] < 180):
                del active[key]
                continue
            boxes.append(t['box'])
            visible.append((key, round(x), round(y)))
            if ms-t.get('read', -1000) >= 65:
                t['read'] = ms
                n = read_number(gray, t['box'], t['kit'])
                if n:
                    t['votes'][n] += 1
            t['size'] += 1
        chunks[-1].append([ms, visible, puck_candidates(gray, boxes) if len(boxes) >= 2 else [], pan, set()])
        prev, last = gray, ms
    # Never carry markers over a new camera angle or a decoder stall.
    out = []
    for chunk in chunks:
        link_puck(chunk)
        # Multiple paths can overlap for a few frames. Don't join unrelated
        # fragments after the ambiguous points are removed.
        streak = []
        for f in chunk + [(None, None, None, None, set())]:
            unique = len(f[4]) == 1
            if streak and (not unique or f[0]-streak[-1][0] > 65 or
                           math.dist(next(iter(f[4])), next(iter(streak[-1][4]))) > 55):
                if len(streak) < 4 or unique and f[0]-streak[-1][0] <= 65:
                    for old in streak:
                        old[4].clear()
                streak.clear()
            if unique:
                streak.append(f)
        out.extend(chunk)
    return encode(out, tracks, meta)


def encode(out, tracks, meta):
    people, mapping, frames = [], {}, []
    for key, t in tracks.items():
        if t['hits'] < 2 or t['size'] < 5:
            continue
        side = t['kit'] ^ int(not meta['home'])
        votes = t['votes'].most_common()
        number = 0
        if votes:
            n, count = votes[0]
            if (count >= 3 and count > 2*sum(c for _, c in votes[1:]) and n in meta['roster'][side]
                    and n not in meta['goalies'][side]):
                number = n
        if t.get('net',0) >= 3:
            number = meta['goalies'][side][0]
        mapping[key] = len(people)+1
        people.append([side, number])
    duplicates = set()
    for ms, visible, _, _, dots in out:
        points, seen, counts = [], {}, [0, 0]
        for key, x, y in sorted(visible, key=lambda item: -tracks[item[0]]['hits']):
            if key not in mapping:
                continue
            i = mapping[key]
            side, n = people[i-1]
            if counts[side] >= 6:
                continue
            if n and (side, n) in seen:
                duplicates.update([i, seen[side, n]])
            seen[side, n] = i
            counts[side] += 1
            points.append([i, x, y])
        if len(dots) == 1 and points:
            points.append([0, *next(iter(dots))])
        frames.append([ms, points])
    for i in duplicates:
        people[i-1][1] = 0
    return dict(people=people, frames=frames)


def stream():
    for line in sys.stdin.buffer:
        ms, pixels = line.split(b' ', 1)
        image = cv.imdecode(np.frombuffer(base64.b64decode(pixels), np.uint8), cv.IMREAD_COLOR)
        if image is None or image.shape != (468, 832, 3):
            raise ValueError('frame')
        yield int(ms), image


if __name__ == '__main__':
    metadata = json.loads(sys.stdin.buffer.readline())
    print(json.dumps(analyse(stream(), metadata, Detector(sys.argv[2]))))
