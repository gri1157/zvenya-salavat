"""Вносит один сыгранный матч «Салавата» в index.html по протоколу khl.ru. Без ИИ и без сети.
Запуск: python3 .github/data/add_game.py index.html протокол.json ГГГГ-ММ-ДД [--today ГГГГ-ММ-ДД] [--dry]
протокол.json — все таблицы страницы /game/1436/<id>/protocol/ (выгружает match_fetch.js).
Что меняет: GAMES, AH (матч), RAW и SE (сезон полевых), G (вратари), INJ (кто сыграл — уже не травмирован),
TEAMS (по LTS, если там уже есть этот матч), UPDATED.
Защита: если что-то не сходится (незнакомый номер игрока, счёт, число игроков, состав по голам) —
ничего не пишет и завершается с кодом 1 и объяснением."""
import json, re, sys, datetime as dt

MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
STR = {'РАВ': 'ev', 'БОЛ': 'pp', 'МЕН': 'sh', 'ПВ': 'en'}
US = 'Салават Юлаев'


class Bad(Exception):
    pass


def flip(s):
    """«Фамилия Имя Е.» из протокола → «Имя Фамилия», как в приложении."""
    w = re.sub(r'\s+[А-ЯЁA-Z][а-яёa-z]{0,2}\.$', '', s.strip()).split()
    return ' '.join(w[1:] + w[:1]) if len(w) >= 2 else s


def sec(t, who=''):
    try:
        a, b = t.split(':'); return int(a) * 60 + int(b)
    except ValueError:
        raise Bad('в протоколе нет времени на льду%s (%r) — khl.ru ещё дописывает протокол' % ((' у ' + who) if who else '', t))


def mmss(x):
    x = round(x); return f"{x // 60:02d}:{x % 60:02d}"


def jdump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


def const(h, name):
    i = h.find('const %s=' % name)
    if i < 0: raise Bad('нет константы ' + name)
    st = i + len('const %s=' % name)
    v, end = json.JSONDecoder().raw_decode(h, st)
    return v, st, end


def parse_so(T, home):
    """Серия буллитов из таблицы «Буллиты» протокола khl.ru: [[наш ли бросок, кто бросал, вратарь, забил]] по порядку
    бросков и счёт серии [наши, их]. Строка — один бросок: бросающий хозяев в 1-й колонке «Игрок», гостей — в 3-й; вратарь,
    которому бросают, — в противоположной «Вратарь». Забил — если счёт серии вырос. Нет таблицы — None."""
    bt = [t for t in T if t['ctx'] and t['ctx'][0] == 'Буллиты']
    if not bt: return None
    att, la, lb, fa, fb = [], 0, 0, 0, 0
    for r in bt[0]['rows'][1:]:
        r = (list(r) + [''] * 5)[:5]
        if not re.match(r'^\d+:\d+$', r[0]): continue
        a, b = map(int, r[0].split(':'))
        # в колонке «Счёт» — счёт серии (иногда после пары бросков раунда, поэтому смотрим рост у своей стороны:
        # у бросавшего за хозяев — первое число, за гостей — второе)
        if r[1]: by_home, who, gk, scored = True, r[1], r[4], a > la; la = max(la, a)
        elif r[3]: by_home, who, gk, scored = False, r[3], r[2], b > lb; lb = max(lb, b)
        else: continue
        fa, fb = a, b
        att.append([1 if by_home == home else 0, who.strip(), gk.strip(), 1 if scored else 0])
    if not att: return None
    return {'r': att, 's': [fa, fb] if home else [fb, fa]}


def build(h, raw, D, today, *, now=None):
    notes = []
    T = raw['tables']
    CAL, _, _ = const(h, 'CAL')
    cal = [c for c in CAL if c[0] == D]
    if not cal: raise Bad('нет матча %s в календаре CAL' % D)
    opp, home = cal[0][2], cal[0][3] == 1
    GAMES, gs, ge = const(h, 'GAMES')
    if any(g['d'] == D for g in GAMES): raise Bad('матч %s уже есть в GAMES' % D)
    if GAMES and GAMES[-1]['d'] > D: raise Bad('матч %s старше последнего в GAMES (%s)' % (D, GAMES[-1]['d']))
    title = raw.get('title', '')
    m = re.search(r'(\d{1,2}) ([а-я]+) (\d{4})', title)
    if not m or '%s-%02d-%02d' % (m.group(3), MON.index(m.group(2)) + 1, int(m.group(1))) != D:
        raise Bad('дата в заголовке протокола не %s: «%s»' % (D, title[:120]))
    if US not in title: raise Bad('в протоколе нет «Салавата»: ' + title[:120])
    # таблицы игроков: первая тройка — хозяева, вторая — гости
    def grp(name):
        return [t for t in T if t['ctx'] and t['ctx'][0] == name and t['rows'] and t['rows'][0][:2] == ['Игрок', '№']]
    gk_t, d_t, f_t = grp('Вратари'), grp('Защитники'), grp('Нападающие')
    if not (len(gk_t) == len(d_t) == len(f_t) == 2): raise Bad('ожидалось по 2 таблицы вратарей/защитников/нападающих')
    side = 0 if home else 1
    RAW, rs, re_ = const(h, 'RAW')
    byn = {r[0]: i for i, r in enumerate(RAW)}
    skaters = []
    zero = []; avgd = []; avgi = []
    for t in (d_t[side], f_t[side]):
        hd = t['rows'][0]; c = {k: hd.index(k) for k in hd}
        for r in t['rows'][1:]:
            if r[c['И']] != '1': continue
            n = int(r[c['№']])
            if n not in byn:  # новичок: строка с номером 0 из заявки или новая строка в конце RAW
                sur_ = r[0].split()[0].replace('ё', 'е')
                z = [k for k, x in enumerate(RAW) if x[0] == 0 and x[1].replace('ё', 'е').split()[-1] == sur_]
                if z:
                    RAW[z[0]][0] = n; byn[n] = z[0]
                    notes.append('новичок %s: номер %d взят из протокола' % (RAW[z[0]][1], n))
                else:
                    RAW.append([n, flip(r[0]), 'D' if t is d_t[side] else 'F', 0, 0, 0, 0, 0, '00:00']); byn[n] = len(RAW) - 1
                    notes.append('новый игрок %s (№%d) добавлен в состав приложения' % (RAW[-1][1], n))
            i = byn[n]
            sur = r[0].split()[0].replace('ё', 'е')[:4]
            if sur not in RAW[i][1].replace('ё', 'е') and not (sur == 'Мадж' and 'Маджо' in RAW[i][1]):
                raise Bad('номер %d: в протоколе %s, в RAW %s' % (n, r[0], RAW[i][1]))
            num = lambda k: int(r[c[k]] or 0)
            def toi_of(r, c, who='%s №%s' % (r[0], r[c['№']])):
                # «-» у игрока в заявке, который так и не вышел на лёд (01.12 Шайхлисламов): 0 минут, если вся строка пустая
                t = (r[c['ВП/И']] or '').strip()
                z = lambda k: (r[c[k]] or '').strip() in ('', '-', '0')
                if t in ('', '-') and all(z(k) for k in ('Ш', 'А', '+/-', 'Штр', 'БВ', 'Вбр', 'СПр', 'БлБ')):
                    zero.append(who); return 0
                if t in ('', '-'):
                    # 01.12: у Шайхлисламова 3 броска, а смен и времени нет — на сайте выпали его смены. Берём его среднее
                    # за сезон, чтобы не портить сезонную цифру; без среднего (первый матч) — протокол не готов
                    avg = RAW[i][8] if RAW[i][3] else ''
                    if not avg or avg == '00:00':
                        raise Bad('в протоколе нет времени на льду у %s (%r), а среднего за сезон нет — khl.ru ещё дописывает протокол' % (who, t))
                    zero.append(who); avgi.append(i); avgd.append('%s: в протоколе нет времени на льду, но строка заполнена — записано его среднее %s' % (who, avg))
                    return sec(avg)
                return sec(t, who)
            skaters.append(dict(i=i, n=n, g=num('Ш'), a=num('А'), pm=num('+/-'), pim=num('Штр'), ppg=num('ШБ'), shg=num('ШМ'),
                                sog=num('БВ'), fo=num('Вбр'), fow=num('ВВбр'), toi=toi_of(r, c), hit=num('СПр'), blk=num('БлБ')))
    partial = len(zero) > 2
    if partial:
        # После тех же 12 часов, что и для MyScore, сохраняем весь официальный
        # состав только при подтверждении матча архивом ниже. Время не угадываем.
        from myscore_to_khl import due
        if (raw.get('src') or not raw.get('id') or len(cal) != 1 or not cal[0][1] or not due(h, D, now)
                or len(skaters) != 20 or len({s['n'] for s in skaters}) != 20
                or len(avgi) != len(zero) or len(avgi) > 4 or 'const TOI_BAD=' not in h):
            raise Bad('нет времени на льду у %d игроков — khl.ru ещё дописывает протокол' % len(zero))
        for s in skaters:
            if s['i'] in avgi:
                s['toi'] = None
        avgd = ['КХЛ не указала время на льду у %d полевых. Оставлены пропуски до уточнения.' % len(avgi)]
        zero = []
    for w in zero:
        if not any(q.startswith(w + ':') for q in avgd): notes.append('%s: в протоколе «-» вместо времени на льду и пустая строка — на лёд не выходил, записан 0:00' % w)
    notes.extend(avgd)
    if not 16 <= len(skaters) <= 20: raise Bad('полевых в составе %d — подозрительно' % len(skaters))
    hd = gk_t[side]['rows'][0]; c = {k: hd.index(k) for k in hd}
    goalies = []
    for r in gk_t[side]['rows'][1:]:
        if r[c['И']] != '1' or not re.match(r'^\d+:\d+$', r[c['ВП']]): continue
        goalies.append(dict(name=r[0], n=int(r[c['№']]), w=int(r[c['В']]), sa=int(r[c['БВ']]), ga=int(r[c['ПШ']]),
                            sv=int(r[c['ОБ']]), so=int(r[c['И"0"']]), toi=sec(r[c['ВП']])))
    if not goalies: raise Bad('нет нашего вратаря с временем на льду')
    # голы
    gt = [t for t in T if t['ctx'] and t['ctx'][0] == 'Заброшенные шайбы']
    if not gt: raise Bad('нет таблицы голов')
    G = []; ph = pa = 0; so_us = so_them = 0
    timeline = []
    for r in gt[0]['rows'][1:]:
        if len(r) < 9 or not re.match(r'^\d+:\d+$', r[3] or ''): continue
        per = int(r[1]) if r[1].isdigit() else 5
        if per > 4 or sec(r[2]) >= 65 * 60:  # победный буллит
            a, b = map(int, r[3].split(':'))
            if (a > ph if home else b > pa): so_us += 1
            else: so_them += 1
            continue
        a, b = map(int, r[3].split(':'))
        if a + b != ph + pa + 1: raise Bad('счёт по ходу матча скачет: %s' % r[3])
        hs = a > ph; ph, pa = a, b
        timeline.append([sec(r[2]), 0 if hs else 1])
        st = STR.get(r[4])
        if not st: raise Bad('незнакомое обозначение гола «%s»' % r[4])
        if hs == home:
            au = re.match(r'№(\d+)', r[5].strip())
            if not au or int(au.group(1)) not in byn: raise Bad('автор гола не найден: ' + r[5])
            ass = [byn[int(x)] for x in re.findall(r'№(\d+)', r[6])]
            if len(ass) > 2 or any(x not in [s['i'] for s in skaters] for x in ass + [byn[int(au.group(1))]]): raise Bad('гол %s: автор/передачи не в составе' % r[3])
            ass += [-1, -1]
            G.append([1, st, byn[int(au.group(1))], ass[0], ass[1], per])
        else:
            G.append([0, st, -1, -1, -1, per])
    gf = sum(1 for g in G if g[0]); ga = len(G) - gf
    so = any(t['ctx'] and t['ctx'][0] == 'Буллиты' for t in T) or so_us
    x = 'Б' if (so or gf == ga) else ('ОТ' if any(g[5] == 4 for g in G) else '')
    if x == 'Б':
        # кто выиграл серию: 1) строка победного буллита на 65:00 («3:2 №81 Маджио») — она есть сразу после матча;
        # 2) итог таблицы «Буллиты»; 3) победа у нашего вратаря. Графа «В» у вратарей khl.ru заполняет не сразу
        # (04.12 была пустой, и матч чуть не внёсся поражением), поэтому она последняя.
        won = None
        if so_us or so_them:
            won = so_us > so_them
        else:
            bt = [t for t in T if t['ctx'] and t['ctx'][0] == 'Буллиты']
            sc = [r[0] for r in (bt[0]['rows'] if bt else []) if r and re.match(r'^\d+:\d+$', r[0])]
            if sc:
                a, b = map(int, sc[-1].split(':'))
                if a != b: won = (a > b) == home
        if won is None and goalies and any(g['w'] for g in goalies):
            won = True
        if won is None:
            raise Bad('серия буллитов: не понятно, кто выиграл (нет победного буллита, итога серии и победы у вратаря)')
        gf, ga = (gf + 1, ga) if won else (gf, ga + 1)
    if gf == ga: raise Bad('ничья после разбора — не понимаю итог')
    res = 'W' if gf > ga else 'L'
    # сверка с кэшем матчей лиги, если он есть
    lc = []
    try:
        LC = json.load(open(__file__.rsplit('/', 1)[0] + '/league-games.json'))['g']
        lc = [v for v in LC.values() if v['d'] == D and US in (v['h'], v['a'])]
        if lc:
            s_ = lc[0]['s'] if home else lc[0]['s'][::-1]
            if s_ != [gf, ga] or lc[0]['x'] != x: raise Bad('счёт %d:%d %s не совпал с кэшем лиги %s %s' % (gf, ga, x, s_, lc[0]['x']))
    except FileNotFoundError:
        pass
    # голы ↔ личная статистика
    if sum(s['g'] for s in skaters) != sum(1 for g in G if g[0]): raise Bad('сумма голов игроков не равна голам в протоколе')
    # большинство и броски
    pt = [t for t in T if t['ctx'] and t['ctx'][0] == 'В неравных составах']
    pf = pa_ = 0
    if pt:
        hd = pt[0]['rows'][0]
        for r in pt[0]['rows'][1:]:
            if r[0] == US: pf = int(r[hd.index('Бол')])
            else: pa_ = int(r[hd.index('Бол')])
    sh = [t for t in T if t['ctx'] and t['ctx'][0] == 'Броски по воротам']
    tot = []
    for t in sh[:2]:
        R = t['rows']; j = [k for k, r in enumerate(R) if r == ['Всего']]
        tot.append(int(R[j[0] + 1][1]) if j else None)
    if len(tot) != 2 or None in tot: raise Bad('нет бросков по воротам')
    if partial:
        if (len(lc) != 1 or str(lc[0]['id']) != str(raw['id'])
                or (lc[0]['h'], lc[0]['a']) != ((US, opp) if home else (opp, US))
                or [r[:2] for r in lc[0].get('gl', [])] != timeline or lc[0]['sh'] != tot
                or sum(s['sog'] for s in skaters) != tot[side]
                or sum(s['pim'] for s in skaters) != lc[0]['pim'][side]):
            raise Bad('неполное время на льду и нет подтверждения статистики в архиве КХЛ')
    sf, sa = (tot[0], tot[1]) if home else (tot[1], tot[0])
    # Пустые ворота входят в командные броски, но не в строку вратаря.
    if len(lc) == 1 and lc[0]['h' if home else 'a'] == US and lc[0]['a' if home else 'h'] == opp:
        ix = 0 if home else 1
        sf, sa = lc[0]['sh'][::1 if home else -1]
        pf, pa_ = lc[0]['pp'][ix][0], lc[0]['pp'][1 - ix][0]
    if sum(s['sog'] for s in skaters) != sf: notes.append('броски игроков %d ≠ командные %d' % (sum(s['sog'] for s in skaters), sf))
    # --- запись ---
    gk = ['Семен Вязовой' if False else None]
    newg = []
    def gname(g):
        for e in re.finditer(r'\{n:(\d+),name:"([^"]+)"', h):
            if int(e.group(1)) == g['n']: return e.group(2)
        nm = flip(g['name']); newg.append((g['n'], nm))
        notes.append('новый вратарь %s (№%d) добавлен' % (nm, g['n']))
        return nm
    for g in goalies: g['app'] = gname(g)
    if len(goalies) == 1:
        gk = [goalies[0]['app'], goalies[0]['sa'], goalies[0]['sv']]
    else:
        gk = ['?', sum(g['sa'] for g in goalies), None]
    if sum(g['sa'] for g in goalies) != sa: notes.append('броски по вратарям %d ≠ броски соперника %d' % (sum(g['sa'] for g in goalies), sa))
    game = {"d": D, "o": opp, "h": 1 if home else 0, "gf": gf, "ga": ga, "r": res, "x": x, "pf": pf, "pa": pa_,
            "dr": sorted(s['i'] for s in skaters), "gk": gk, "est": 0, "g": G}
    ah = [D, sf, sa, [[g['app'], g['toi'], g['sa'], g['sv']] for g in goalies], [[s['i'], s['toi'], s['pm'], s['sog']] for s in skaters]]
    # Среднее КХЛ = полные секунды за все игры / число игр с отбрасыванием доли секунды.
    # Нельзя каждый раз умножать округлённое среднее за предыдущие матчи.
    archive = const(h, 'AH')[0]
    for s in skaters:
        r = RAW[s['i']]; gp = r[3]
        times = [v[1] for row in archive for v in (row[4] or []) if v[0] == s['i']]
        if s['toi'] is not None:
            known = [v for v in times if v is not None]
            total, count = (sum(known), len(known)) if len(times) == gp else (sec(r[8]) * gp, gp)
            r[8] = mmss((total + s['toi']) // (count + 1))
        r[3] = gp + 1
        r[4] += s['g']; r[5] += s['a']; r[6] += s['pm']; r[7] += s['pim']
    out = h[:rs] + '[' + ',\n '.join(jdump(r) for r in RAW) + ']' + h[re_:]
    # GAMES, AH
    _, gs, ge = const(out, 'GAMES'); out = out[:ge - 1] + ',' + jdump(game) + out[ge - 1:]
    _, as_, ae = const(out, 'AH'); out = out[:ae - 1] + ',' + jdump(ah) + out[ae - 1:]
    # SE
    SE, ss, se = const(out, 'SE')
    for s in skaters:
        nm = RAW[s['i']][1]; v = SE.get(nm, [0] * 8)
        for k, add in enumerate([1, s['sog'], s['hit'], s['blk'], s['fo'], s['fow'], s['ppg'], s['shg']]): v[k] += add
        SE[nm] = v
    out = out[:ss] + jdump(SE) + out[se:]
    # G (вратари): новые вратари и пустая строка сезона 26, если её ещё нет
    if newg:
        gi = out.find('const G=['); ge_ = out.find('\n];', gi)
        if gi < 0 or ge_ < 0: raise Bad('не нашёл константу G')
        out = out[:ge_] + ''.join(',\n {n:%d,name:%s,s:{}}' % (n_, jdump(nm)) for n_, nm in newg) + out[ge_:]
    for g in goalies:
        e0 = re.search(r'\{n:%d,name:"[^"]+",s:\{' % g['n'], out)
        if e0 and '"26":' not in out[e0.end():out.find('}}', e0.end())]:
            out = out[:e0.end()] + '"26":[["Салават Юлаев",0,0,0,0,0,0,"00:00"]]' + (',' if out[e0.end()] != '}' else '') + out[e0.end():]
    # G (вратари): строка сезона 26 за «Салават»
    for g in goalies:
        pat = re.compile(r'(\{n:%d,name:"[^"]+",s:\{"26":\[\["Салават Юлаев",)(\d+),(\d+),(\d+),(\d+),(\d+),(\d+),"(\d+:\d+)"\]' % g['n'])
        mm = pat.search(out)
        if not mm: raise Bad('у вратаря %s нет строки сезона 26' % g['app'])
        gp, w, gaa, sa_, sv, sho, avg = int(mm[2]), int(mm[3]), int(mm[4]), int(mm[5]), int(mm[6]), int(mm[7]), mm[8]
        times = [v[1] for row in archive for v in row[3] if v[0] == g['app'] and v[1] > 0]
        prev = sum(times) if len(times) == gp else sec(avg) * gp
        new = '%s%d,%d,%d,%d,%d,%d,"%s"]' % (mm[1], gp + 1, w + (0 if x == 'Б' else g['w']), gaa + g['ga'], sa_ + g['sa'], sv + g['sv'], sho + g['so'], mmss((prev + g['toi']) // (gp + 1)))
        out = out[:mm.start()] + new + out[mm.end():]
    # INJ: кто сыграл — уже в строю
    INJ, is_, ie = const(out, 'INJ')
    played = {RAW[s['i']][1] for s in skaters if (s['toi'] or 0) > 0} | {g['app'] for g in goalies if g['toi'] > 0}
    back = [n for n in INJ if n in played]
    for n in back: INJ.pop(n)
    if back: notes.append('сыграли и убраны из травмированных/«Тороса»: ' + ', '.join(back))
    out = out[:is_] + jdump(INJ) + out[ie:]
    # GINJ: вратарь сыграл — уже не «в Торосе» и не травмирован
    if 'const GINJ=' in out:
        GINJ, gs, ge = const(out, 'GINJ')
        gback = [n for n in GINJ if n in played]
        for n in gback: GINJ.pop(n)
        if gback:
            notes.append('вратари сыграли и убраны из травмированных/«Тороса»: ' + ', '.join(gback))
            out = out[:gs] + jdump(GINJ) + out[ge:]
    # Устаревшая дата восстановления не должна примениться к новой травме.
    if 'const RET=' in out:
        ret, start, end = const(out, 'RET')
        if played.intersection(ret):
            out = out[:start] + jdump({n: v for n, v in ret.items() if n not in played}) + out[end:]
    # TEAMS по LTS, если там уже этот матч
    LTS, _, _ = const(out, 'LTS')
    TEAMS, ts, te = const(out, 'TEAMS')
    ngp = len(GAMES) + 1
    tdate = None
    older = [t[0] for t in TEAMS if LTS['t'].get(t[0], {}).get('gp', 0) < t[2]]
    if LTS['t'].get(US, {}).get('gp') == ngp and older:
        notes.append('таблица TEAMS не тронута: она новее статистики khl.ru у ' + ', '.join(older))
    elif LTS['t'].get(US, {}).get('gp') == ngp:
        new = []
        for t in TEAMS:
            z = LTS['t'][t[0]]; w = z['w'] + z['otw'] + z['sow']; lo = z['otl'] + z['sol']
            if z['pts'] != 2 * w + lo or z['gp'] != w + lo + z['l']: raise Bad('LTS не сходится у ' + t[0])
            new.append([t[0], t[1], z['gp'], w, lo, z['gf'], z['ga'], z['pts'], z['otw'] + z['sow']])
        out = out[:ts] + jdump(new) + out[te:]
        y, mo, dd = map(int, LTS['d'].split('-')); tdate = '%d %s' % (dd, MON[mo - 1])
        out = re.sub(r'Таблица на \d+ [а-я]+', 'Таблица на ' + tdate, out)
    else:
        notes.append('таблица TEAMS не тронута: в LTS у «Салавата» %s матчей, а с этим матчем %d' % (LTS['t'].get(US, {}).get('gp'), ngp))
    # UPDATED
    mu = re.search(r'const UPDATED=\{n:(\d+),date:"[^"]*",table:"([^"]*)",after:"[^"]*"\};', out)
    if not mu: raise Bad('не нашёл UPDATED')
    y, mo, dd = map(int, today.split('-')); y2, mo2, dd2 = map(int, D.split('-'))
    sc = '%d:%d%s' % (gf, ga, (' ' + x) if x else '')
    upd = 'const UPDATED={n:%d,date:"%d %s %d",table:"%s",after:"матча с %s (%d %s, %s)"};' % (
        int(mu[1]) + 1, dd, MON[mo - 1], y, tdate or mu[2], opp, dd2, MON[mo2 - 1], sc)
    out = out[:mu.start()] + upd + out[mu.end():]
    # серия буллитов: кто бросал, против кого, забил ли — для разбора матча в приложении и бота
    if x == 'Б' and 'const SOS=' in out:
        so_rec = parse_so(T, home)
        if so_rec:
            if (so_rec['s'][0] > so_rec['s'][1]) != (res == 'W'): notes.append('серия буллитов %d:%d не совпала с итогом матча' % tuple(so_rec['s']))
            SS, ss_, se_ = const(out, 'SOS'); SS[D] = so_rec
            out = out[:ss_] + jdump(SS) + out[se_:]
    # Отмечаем и старые оценки, и явные пропуски. Они не подтверждают игровое время.
    if avgi and 'const TOI_BAD=' in out:
        TB, ts, te = const(out, 'TOI_BAD')
        if TB.get(D) != 'all':
            TB[D] = sorted(set((TB.get(D) or []) + avgi))
            out = out[:ts] + jdump(TB) + out[te:]
    summary = '%s %s %s %s, полевых %d, вратари: %s' % (D, 'дома' if home else 'в гостях', opp, sc, len(skaters), ', '.join('%s %d/%d' % (g['app'], g['sv'], g['sa']) for g in goalies))
    return out, summary, notes


def so_only(h, raw, D):
    """Дописать серию буллитов уже внесённого матча (внесён до того, как сборщик начал их запоминать)."""
    GAMES, _, _ = const(h, 'GAMES')
    g = next((g for g in GAMES if g['d'] == D), None)
    if not g: raise Bad('матча %s нет в GAMES' % D)
    if g.get('x') != 'Б': raise Bad('матч %s закончился не буллитами' % D)
    cal = [c for c in const(h, 'CAL')[0] if c[0] == D]
    if not cal: raise Bad('нет матча %s в календаре CAL' % D)
    if US not in raw.get('title', ''): raise Bad('в протоколе нет «Салавата»: ' + raw.get('title', '')[:120])
    rec = parse_so(raw['tables'], cal[0][3] == 1)
    if not rec: raise Bad('в протоколе нет таблицы «Буллиты»')
    if (rec['s'][0] > rec['s'][1]) != (g['r'] == 'W'): raise Bad('серия %d:%d не совпала с итогом матча (%s)' % (rec['s'][0], rec['s'][1], g['r']))
    SS, a, b = const(h, 'SOS'); SS[D] = rec
    return h[:a] + jdump(SS) + h[b:], rec


def main():
    if '--so' in sys.argv:  # python3 add_game.py --so index.html протокол.json дата
        a = [x for x in sys.argv[1:] if not x.startswith('--')]
        h = open(a[0], encoding='utf-8').read()
        try:
            out, rec = so_only(h, json.load(open(a[1], encoding='utf-8')), a[2])
        except Bad as e:
            print('НЕ СХОДИТСЯ, ничего не пишу:', e); sys.exit(1)
        print('Серия буллитов %s: %d бросков, %d:%d' % (a[2], len(rec['r']), rec['s'][0], rec['s'][1]))
        open(a[0], 'w', encoding='utf-8').write(out); print('Записано.')
        return
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    path, rawp, D = a[0], a[1], a[2]
    ti = sys.argv.index('--today') if '--today' in sys.argv else -1
    today = sys.argv[ti + 1] if ti > 0 else (dt.datetime.utcnow() + dt.timedelta(hours=5)).date().isoformat()
    h = open(path, encoding='utf-8').read()
    try:
        out, summary, notes = build(h, json.load(open(rawp, encoding='utf-8')), D, today)
    except Bad as e:
        print('НЕ СХОДИТСЯ, ничего не пишу:', e); sys.exit(1)
    print('Матч:', summary)
    for n in notes: print(' •', n)
    if '--dry' not in sys.argv:
        open(path, 'w', encoding='utf-8').write(out); print('Записано.')


if __name__ == '__main__':
    main()
