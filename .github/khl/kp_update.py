"""Вносит официальные протоколы сайта КХЛ (скорость, пробег, время в большинстве и меньшинстве,
кто на льду при голах, командные показатели) в константы KP, KG, KT файла index.html.
При догрузке заполняет только явно отмеченные пропуски времени на льду.

Запуск: python3 .github/khl/kp_update.py index.html khl.json [--force]
khl.json — то, что вернула функция zvKHL(...) из .github/khl/khl-browser.js: {"ND":{...},"C":[...]}.
Без --force уже внесённые даты не перезаписываются.
"""
import json, math, sys
from pathlib import Path

src, data = sys.argv[1], sys.argv[2]
force = '--force' in sys.argv
h = open(src, encoding='utf-8').read()
dec = json.JSONDecoder()


def span(k):
    i = h.find('const ' + k + '=')
    assert i >= 0, k
    a = i + len('const ' + k + '=')
    v, e = dec.raw_decode(h, a)
    return v, a, e


def sec(t):
    if not t or ':' not in str(t):
        return 0
    m, s = str(t).split(':')
    return int(m) * 60 + int(s)


RAW, _, _ = span('RAW')
idx = {r[0]: k for k, r in enumerate(RAW) if r[0]}
GAMES, _, _ = span('GAMES')
KP, _, _ = span('KP')
KG, _, _ = span('KG')
KT, _, _ = span('KT')
source = json.load(open(data, encoding='utf-8'))
C, names = source['C'], source.get('ND') or {}
AH = span('AH')[0] if 'const AH=' in h else []
unknown = span('TOI_BAD')[0] if 'const TOI_BAD=' in h else {}
refs = span('TOI_REF')[0] if 'const TOI_REF=' in h else {}
restored = set()
KIND = {'РАВ': 'ev', 'БОЛ': 'pp', 'МЕН': 'sh'}
year = {m: (2026 if m >= 8 else 2027) for m in range(1, 13)}
done, skipped = [], []


def surname(s):
    s = s.lower().replace('ё', 'е')
    return 'маджо' if s == 'маджио' else s


def restore_toi(g, d):
    # Только null, введённый сборщиком. Старые числовые оценки и отметку «all» сохраняем.
    flags = unknown.get(d)
    if not isinstance(flags, list) or not flags:
        return
    games = [m for m in GAMES if m['d'] == d]
    history = [a for a in AH if a[0] == d]
    if len(games) != 1 or len(history) != 1 or sum(x['date'] == g['date'] for x in C) != 1:
        return
    game, rows = games[0], history[0][4]
    opponent = {'Торпедо': 'Торпедо НН', 'Драконы': 'Шанхай Дрэгонс', 'ХК Сочи': 'Сочи'}.get(g.get('opp'), g.get('opp'))
    if not rows or not opponent or game['o'] != opponent or game['h'] != g.get('h') or game['h'] not in (0, 1):
        return
    try:
        path = Path(__file__).resolve().parents[1] / 'data' / 'league-games.json'
        match = json.loads(path.read_text(encoding='utf-8'))['g'][str(g['id'])]
    except (OSError, ValueError, KeyError, TypeError):
        return
    clubs = ['Салават Юлаев', opponent] if game['h'] else [opponent, 'Салават Юлаев']
    if (not isinstance(match, dict) or match.get('d') != d or match.get('id') != g['id'] or
            [match.get('h'), match.get('a')] != clubs):
        return
    # После удаления ФИО в zvKHL у полевого №, роль, ... секунды, смены, ... километры.
    roster = sorted(game['dr'])
    if (len(set(roster)) != len(roster) or sorted(r[0] for r in rows) != roster or
            sorted(idx[p[0]] for p in g['P']) != roster):
        return
    for p in g['P']:
        n = p[0]
        who = names.get(str(n))
        player = RAW[idx[n]]
        if (sum(r[0] == n for r in RAW) != 1 or p[1] != player[2] or not isinstance(who, str) or
                not who.strip() or surname(who.split()[0]) != surname(player[1].split()[-1])):
            return
    players = {idx[p[0]]: p for p in g['P']}
    for r in rows:
        i = r[0]
        if i not in flags or r[1] is not None:
            continue
        p = players[i]
        seconds, shifts, km = p[13], p[14], p[26]
        if (type(seconds) is not int or seconds <= 0 or type(shifts) is not int or shifts <= 0 or
                type(km) not in (int, float) or not math.isfinite(km) or km <= 0):
            continue
        ref = refs.get(d, {}).get(str(i))
        if ref is not None:
            if ref[0] not in (None, seconds):
                continue
            ref[0] = seconds
        r[1] = seconds
        restored.add(i)
        flags.remove(i)
    if not flags:
        del unknown[d]


for g in C:
    dd, mm = g['date'].split('.')
    d = '%d-%s-%s' % (year[int(mm)], mm, dd)
    if not g.get('P'):
        skipped.append((d, 'протокол на сайте КХЛ пустой'))
        continue
    if d in KP and not force:
        skipped.append((d, 'уже внесён'))
        continue
    if not any(x['d'] == d for x in GAMES):
        skipped.append((d, 'матча ещё нет в GAMES — сначала его вносит сборщик'))
        continue
    miss = [p[0] for p in g['P'] if p[0] not in idx]
    if miss:
        skipped.append((d, 'нет в RAW номеров %s' % miss))
        continue
    oppg = [k[0] for k in g['GKT']]
    ourg = [k[0] for k in g['GK']]
    og = []
    for x in g['G']:
        per, t, our, kind, sc, a1, a2, onU, onT = x
        if not kind:
            continue
        k = KIND[kind]
        conc = [int(v) for v in (onT if our else onU).split(',') if v]
        if k == 'ev' and not any(v in (oppg if our else ourg) for v in conc):
            k = 'en'
        onn = [idx[int(v)] for v in onU.split(',') if v and int(v) in idx and int(v) not in ourg]
        og.append([t, our, k, onn, len([v for v in onT.split(',') if v]) - (1 if any(int(v) in oppg for v in onT.split(',') if v) else 0)])
    KG[d] = og
    KP[d] = [[idx[p[0]], p[16], p[17], p[19], p[20], p[11], p[12], p[14], p[24], p[25], p[26], p[21], p[22], p[23]] for p in g['P']]
    tm = g['tm']
    cp = tm['Командные показатели']
    vv = tm['Время владения шайбой и пройденная дистанция']
    tl = tm['Время на льду']
    f = lambda v: float(v) if v not in ('', None) else 0
    KT[d] = [sec(vv[0][0]), sec(vv[1][0]), f(vv[0][1]), f(vv[1][1]), sec(cp[0][2]), sec(cp[1][2]), int(cp[0][1]), int(cp[1][1]),
             int(cp[0][0]), int(cp[1][0]), int(cp[0][3]), int(cp[1][3]), int(cp[0][4]), int(cp[1][4]), sec(tl[0][1]), sec(tl[0][2])]
    restore_toi(g, d)
    done.append(d)

if restored:
    for i in restored:
        # Сезонное среднее ведёт сборщик КХЛ. Не перезаписываем его после догрузки смен.
        if refs:
            continue
        times = [r[1] for a in AH for r in a[4] or [] if r[0] == i]
        known = [t for t in times if t is not None]
        if len(times) == RAW[i][3] and known and all(type(t) is int and t >= 0 for t in known):
            minutes, seconds = divmod(sum(known) // len(known), 60)
            RAW[i][8] = '%02d:%02d' % (minutes, seconds)
    compact = lambda rows: json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
    if refs:
        _, a, e = span('TOI_REF')
        h = h[:a] + compact(refs) + h[e:]
    for k, value in (('AH', compact(AH)), ('TOI_BAD', compact(unknown)),
                     ('RAW', '[' + ',\n '.join(compact(r) for r in RAW) + ']')):
        _, a, e = span(k)
        h = h[:a] + value + h[e:]

js = lambda v: json.dumps(dict(sorted(v.items())), ensure_ascii=False, separators=(',', ':'))
for k, v in (('KP', KP), ('KG', KG), ('KT', KT)):
    _, a, e = span(k)
    h = h[:a] + js(v) + h[e:]
open(src, 'w', encoding='utf-8').write(h)
print(json.dumps({'внесено': done, 'пропущено': skipped}, ensure_ascii=False, indent=1))
