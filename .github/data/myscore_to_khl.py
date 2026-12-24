"""Запасной путь «Сборщика матча»: если протокола khl.ru нет (сайт не открывается или протокол пустой), матч вносится по MyScore.
Скрипт перекладывает страницу матча MyScore (.github/data/myscore.js --date) в таблицы того же вида, что протокол khl.ru,
и дальше матч вносит обычный add_game.py со всеми его проверками. Номера и амплуа игроков берутся из состава приложения (RAW):
на MyScore их нет. Чего у MyScore нет совсем — скорости, пробега, смен, времени в большинстве — то дозаберёт «Протоколы КХЛ»,
когда khl.ru заработает. MyScore не считает время овертайма, поэтому в матчах с ОТ время на льду немного занижено.

Запуск:
  python3 .github/data/myscore_to_khl.py --due index.html ГГГГ-ММ-ДД   → код 0, если с начала матча прошло 12 часов и пора идти в запас
  python3 .github/data/myscore_to_khl.py index.html ms.json ГГГГ-ММ-ДД khl.json"""
import json, os, re, sys, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
import add_game as A

US = 'Салават Юлаев'
WAIT_H = 12  # сначала ждём khl.ru: утренний запуск и повтор в 13:05 по Уфе
norm = lambda s: s.lower().replace('ё', 'е').strip()
TR = dict(zip('абвгдезийклмнопрстуфцы', 'abvgdeziyklmnoprstufcy'), ё='e', ж='zh', х='kh', ч='ch', ш='sh', щ='sch', ъ='', ь='', э='e', ю='yu', я='ya')
lat = lambda s: ''.join(TR.get(ch, ch) for ch in norm(s)).replace('kh', 'h').replace('y', 'i').replace('j', 'i')
sur = lambda s: norm(re.sub(r'\s+[А-ЯЁA-Z][а-яёa-z\-]{0,3}\.$', '', s.strip()).split()[0]) if s.strip() else ''
z = lambda v: '0' if v in ('-', '', None) else str(v).replace('%', '')


def due(h, D, now=None):
    CAL, _, _ = A.const(h, 'CAL')
    c = [x for x in CAL if x[0] == D]
    if not c:
        return False
    y, m, d = map(int, D.split('-')); hh, mm = map(int, (c[0][1] or '19:00').split(':'))
    start = dt.datetime(y, m, d, hh, mm, tzinfo=dt.timezone(dt.timedelta(hours=3)))  # время в CAL московское
    return (now or dt.datetime.now(dt.timezone.utc)) >= start + dt.timedelta(hours=WAIT_H)


def convert(h, m, D, official=None):
    CAL, _, _ = A.const(h, 'CAL'); RAW, _, _ = A.const(h, 'RAW')
    cal = [c for c in CAL if c[0] == D]
    if not cal: raise A.Bad('нет матча %s в календаре' % D)
    opp, home = cal[0][2], cal[0][3] == 1
    if (m.get('home') == US) != home: raise A.Bad('MyScore: «Салават» не там (дома/в гостях), где в календаре')
    us = 'h' if home else 'a'
    by = {}
    for i, r in enumerate(RAW):
        by.setdefault(norm(r[1].split()[-1]), []).append(i)

    def raw_of(name):
        s = sur(name); ids = by.get(s, [])
        # КХЛ 902384 и MyScore пишут «Маджио», в RAW у этого нападающего «Маджо».
        if s in ('маджо', 'маджио'):
            ids = by.get('маджо', []) + by.get('маджио', [])
            if len(ids) == 1:
                n, full, role = RAW[ids[0]][:3]
                if (norm(name).split() not in ([s, 'м.'], [s, 'мэттью']) or
                        norm(full) not in ('мэттью маджо', 'мэттью маджио') or n != 81 or role != 'F' or
                        sum(r[0] == n for r in RAW) != 1):
                    raise A.Bad('MyScore: не подтверждено соответствие нападающему №81')
        if not ids and re.match(r'^[a-z]', s):
            ids = [i for i, r in enumerate(RAW) if lat(r[1].split()[-1])[:6] == lat(s)[:6]]
        if len(ids) != 1: raise A.Bad('MyScore: игрока «%s» нет в составе приложения (или он не один)' % name)
        return ids[0]
    G_ = {norm(e.group(2).split()[-1]): int(e.group(1)) for e in re.finditer(r'\{n:(\d+),name:"([^"]+)"', h)}
    flip = lambda i: ' '.join(RAW[i][1].split()[1:] + RAW[i][1].split()[:1])
    sk = next((t for t in m['tables'] if t['head'] and t['head'][0].upper() == 'ИГРОК'), None)
    gk = next((t for t in m['tables'] if t['head'] and t['head'][0].upper() == 'ВРАТАРЬ'), None)
    if not sk or not gk: raise A.Bad('MyScore: нет таблиц игроков')
    H = [x.upper() for x in sk['head']]; c = {k: H.index(k) for k in H}
    # голы в большинстве и в меньшинстве — из событий матча
    goals = [x for x in m['inc'] if x.get('score') and x.get('per', 0) <= 4]
    ppg, shg = {}, {}
    for x in goals:
        if x['side'] != us: continue
        i = raw_of(x['p'])
        if x['sub'] == 'Большинство': ppg[i] = ppg.get(i, 0) + 1
        if x['sub'] == 'Меньшинство': shg[i] = shg.get(i, 0) + 1
    SKH = ['Игрок', '№', 'И', 'Ш', 'А', 'О', '+/-', 'Штр', 'ШБ', 'ШМ', 'БВ', 'Вбр', 'ВВбр', 'ВП/И', 'СПр', 'БлБ']
    d_rows, f_rows = [SKH], [SKH]
    seen = set()
    for r in sk['rows']:
        if len(r) != len(H) or r[c['КОМАНДА']] != 'САЛ': continue
        i = raw_of(r[0]); n = RAW[i][0]
        if i in seen: raise A.Bad('MyScore: повтор игрока в таблице полевых')
        seen.add(i)
        if not n: raise A.Bad('MyScore: у %s нет номера в составе приложения' % RAW[i][1])
        row = [flip(i), str(n), '1', z(r[c['Г']]), z(r[c['ПЕР']]), z(r[c['О']]), z(r[c['+/-']]), z(r[c['ШТР']]), str(ppg.get(i, 0)), str(shg.get(i, 0)),
               z(r[c['БР']]), z(r[c['ВБ']]), z(r[c['ВБВ']]), r[c['ВР']] if re.match(r'^\d+:\d\d$', r[c['ВР']]) else '-', z(r[c['СИЛ']]), z(r[c['БЛ']])]
        (d_rows if RAW[i][2] == 'D' else f_rows).append(row)
    if official:
        # Неполный хронометраж КХЛ не повод терять игроков в резервном составе.
        expected = set()
        for role in ('Защитники', 'Нападающие'):
            boards = [t['rows'] for t in official['tables'] if t.get('ctx', [])[:1] == [role]
                      and t['rows'] and t['rows'][0][:2] == ['Игрок', '№']]
            if len(boards) != 2:
                continue
            table = boards[0 if home else 1]
            col = table[0].index('И')
            expected.update(int(r[1]) for r in table[1:] if len(r) > col and r[col] == '1')
        if expected - {RAW[i][0] for i in seen}:
            raise A.Bad('MyScore: в резервном составе отсутствуют игравшие по протоколу КХЛ')
    sc = m.get('sc') or []
    if len(sc) != 2: raise A.Bad('MyScore: нет итогового счёта')
    our, their = (sc[0], sc[1]) if home else (sc[1], sc[0])
    GH = ['Игрок', '№', 'И', 'В', 'П', 'ИБ', 'БВ', 'ПШ', 'ОБ', '%ОБ', 'КН', 'Ш', 'А', 'И"0"', 'Штр', 'ВП']
    gh = [x.upper() for x in gk['head']]; gc = {k: gh.index(k) for k in gh}
    g_rows = [GH]; ours = [r for r in gk['rows'] if len(r) == len(gh) and r[gc['КОМАНДА']] == 'САЛ' and re.match(r'^\d+:\d\d$', r[gc['ВР']])]
    best = max(ours, key=lambda r: A.sec(r[gc['ВР']])) if ours else None
    for r in ours:
        n = G_.get(sur(r[0]))
        if not n: raise A.Bad('MyScore: вратаря «%s» нет в приложении' % r[0])
        sv, sa = (int(x) for x in r[gc['СВ']].split('-'))
        w = 1 if r is best and our > their else 0
        g_rows.append([r[0], str(n), '1', str(w), str(int(r is best and not w)), '0', str(sa), str(sa - sv), str(sv), '', '', '0', '0', '1' if sa == sv and A.sec(r[gc['ВР']]) >= 3300 else '0', z(r[gc['ШТР']]), r[gc['ВР']]])
    # голы: время с начала матча, счёт «хозяева:гости», вид гола, автор и передачи с номерами
    KIND = {'Большинство': 'БОЛ', 'Меньшинство': 'МЕН', 'Пустые ворота': 'ПВ'}
    gt = [['Ш', 'Пер', 'Вр', 'Счет', '', 'Автор', 'Передача', m['home'], m['away']]]
    for k, x in enumerate(goals, 1):
        mm, ss = map(int, x['t'].split(':')); per = x['per']
        t = (min(per, 4) - 1) * 1200 + mm * 60 + ss
        a, b = (int(v) for v in x['score'].split('-'))
        if x['side'] == us:
            au = raw_of(x['p']); asn = [raw_of(y) for y in x['a']]
            author = '№%d %s' % (RAW[au][0], flip(au)); ast = ' '.join('№%d %s' % (RAW[j][0], flip(j)) for j in asn)
        else:
            author, ast = '№0 соперник', ''
        gt.append([str(k), str(min(per, 4)), A.mmss(t), '%d:%d' % (a, b), KIND.get(x['sub'], 'РАВ'), author, ast, '', ''])
    tables = [{'ctx': ['Заброшенные шайбы'], 'rows': gt}]
    so = any(x.get('per', 0) >= 5 for x in m['inc']) or (our != their and sum(1 for x in goals if x['side'] == us) == sum(1 for x in goals if x['side'] != us))
    if so:  # как у khl.ru: победный буллит строкой на 65:00 с итоговым счётом (хозяева:гости)
        gt.append([str(len(gt)), '5', '65:00', '%d:%d' % (sc[0], sc[1]), '', '', '', '', ''])
        tables.append({'ctx': ['Буллиты'], 'rows': [['Буллиты']]})
    empty_sk, empty_g = [SKH], [GH]
    for side in ('h', 'a'):
        mine = side == us
        tables += [{'ctx': ['Вратари'], 'rows': g_rows if mine else empty_g}, {'ctx': ['Защитники'], 'rows': d_rows if mine else empty_sk},
                   {'ctx': ['Нападающие'], 'rows': f_rows if mine else empty_sk}]
    st = m.get('st') or {}
    pen = st.get('Удаления')
    if pen:  # своё большинство = удаления соперника (приблизительно: двойные и обоюдные MyScore не различает)
        tables.append({'ctx': ['В неравных составах'], 'rows': [['Команда', 'И', 'Бол'], [m['home'], '1', str(pen[1])], [m['away'], '1', str(pen[0])]]})
    sog = st.get('Ударов в створ')
    if not sog: raise A.Bad('MyScore: нет бросков в створ')
    hg = sum(1 for x in goals if x['side'] == 'h'); ag = len(goals) - hg
    for g_, s_ in ((hg, sog[0]), (ag, sog[1])):
        tables.append({'ctx': ['Броски по воротам'], 'rows': [['Ш', 'БВ', '%БВ'], ['Всего'], [str(g_), str(s_), '']]})
    y, mo, d = map(int, D.split('-'))
    title = '%s - %s: счет, протокол игры (по MyScore) %d %s %d' % (m['home'], m['away'], d, A.MON[mo - 1], y)
    return {'title': title, 'tables': tables, 'src': 'myscore'}


def main():
    if sys.argv[1] == '--due':
        h = open(sys.argv[2], encoding='utf-8').read()
        sys.exit(0 if due(h, sys.argv[3]) else 1)
    h = open(sys.argv[1], encoding='utf-8').read(); m = json.load(open(sys.argv[2], encoding='utf-8')); D = sys.argv[3]
    try:
        path = sys.argv[5] if len(sys.argv) > 5 else None
        official = json.load(open(path, encoding='utf-8')) if path and os.path.isfile(path) else None
        raw = convert(h, m, D, official)
    except A.Bad as e:
        print('MyScore → протокол не собран:', e); sys.exit(1)
    json.dump(raw, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False)
    print('%s: протокол собран по MyScore' % D)


if __name__ == '__main__':
    main()
