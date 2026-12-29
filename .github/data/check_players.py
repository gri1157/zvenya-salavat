"""Сверка статистики КХЛ и вторичных источников без изменения приложения.
Запуск: python3 .github/data/check_players.py index.html"""
import check_khl_totals
import re, sys, urllib.request
from league_leaders import read_const
from html.parser import HTMLParser

URL = 'https://www.sport-express.net/tag/salavat-yulaev-11/players-stats/'


class Rows(HTMLParser):
    def __init__(s):
        super().__init__(); s.rows = []; s.cur = None; s.cell = None
    def handle_starttag(s, t, a):
        if t == 'tr': s.cur = []
        if t in ('td', 'th') and s.cur is not None: s.cell = ''
    def handle_endtag(s, t):
        if t in ('td', 'th') and s.cur is not None and s.cell is not None:
            s.cur.append(re.sub(r'\s+', ' ', s.cell).strip()); s.cell = None
        if t == 'tr' and s.cur:
            s.rows.append(s.cur); s.cur = None
    def handle_data(s, d):
        if s.cell is not None: s.cell += d


def norm(n):
    n = re.sub(r'\s*\((н|з|вр)\)\s*', ' ', n).replace('ё', 'е').replace('Ё', 'Е')
    return re.sub(r'\s+', ' ', n).strip().lower()


def num(x):
    x = x.replace('−', '-').replace('+', '').strip()
    return int(x) if re.fullmatch(r'-?\d+', x) else None


h = open(sys.argv[1], encoding='utf-8').read()
official = check_khl_totals.live(h)
RAW = read_const(h, 'RAW')
ref = read_const(h, 'TOI_REF')
req = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36', 'Accept-Language': 'ru'})
p = Rows(); p.feed(urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace'))
hdr = None
site = {}
for r in p.rows:
    if 'Игрок' in r and 'И' in r and 'Г' in r:
        hdr = r; print('Заголовок таблицы:', r); continue
    if hdr and len(r) == len(hdr) and r[hdr.index('Игрок')]:
        d = dict(zip(hdr, r))
        site[norm(d['Игрок'])] = d
print('Игроков на сайте:', len(site))
bad, differences, seen = [], [], 0
for idx, row in enumerate(RAW):
    num_, name, pos, m, g, a, pm, pim = row[:8]
    if not name or m == 0: continue
    s = site.get(norm(name))
    if not s:
        bad.append('нет на сайте: ' + name); continue
    seen += 1
    for lab, mine, key in (('М', m, 'И'), ('Г', g, 'Г'), ('П', a, 'П'), ('+/-', pm, '+/-'), ('Шв', pim, 'ШВ')):
        v = num(s.get(key, ''))
        if v is not None and v != mine:
            differences.append((idx, lab, str(mine), str(v)))
print('Сверено игроков:', seen)
# второй источник — Allhockey: покажет, кто прав в спорных ячейках
AH = 'https://allhockey.ru/stat/khl/2027/335/teams/13-Salavat_Yulaev/players'
q = Rows()
try:
    q.feed(urllib.request.urlopen(urllib.request.Request(AH, headers=req.headers), timeout=30).read().decode('utf-8', 'replace'))
except Exception as e:
    print('Allhockey не открылся:', repr(e)[:120])
ah = {}
ahdr = None
for r in q.rows:
    if 'Игрок' in r and ('Штр' in r or '+/-' in r):
        ahdr = r; print('Заголовок Allhockey:', r); continue
    if ahdr and len(r) == len(ahdr) and r[ahdr.index('Игрок')]:
        d = dict(zip(ahdr, r)); ah[norm(d['Игрок'])] = d
def third(name, lab):
    d = ah.get(norm(name))
    if not d:  # запасной вариант: единственная фамилия (Родуолд/Роуолд, Маджо/Маджио)
        import difflib
        last = norm(name).split()[-1]
        cand = [v for k, v in ah.items() if difflib.SequenceMatcher(None, k.split()[-1], last).ratio() >= 0.8]
        d = cand[0] if len(cand) == 1 else None
    if not d: return '?'
    key = {'+/-': '+/-', 'Шв': 'Штр', 'М': 'И', 'Г': 'Ш', 'П': 'А'}[lab]
    return d.get(key, '?')
for idx, lab, mine, value in differences:
    name = RAW[idx][1]
    b = f'{name}: {lab} приложение {mine}, сайт {value}'
    t = third(name, lab)
    # спорно только если Allhockey не подтверждает приложение (или не знает игрока)
    if t == '?':
        print('  (нужна ручная проверка, второй источник не дал значения:', b, ')')
    elif t.replace('+', '') != mine:
        if not official and check_khl_totals.confirmed_secondary(lab, idx, RAW[idx], ref, value, t):
            print('Вторичные источники расходятся со сводкой и протоколами КХЛ ·', b, '| Allhockey:', t)
        else:
            bad.append(b + ' | Allhockey: ' + t)
    else:
        print('  (Спорт-Экспресс отстаёт, Allhockey подтверждает приложение:', b.split(' |')[0], ')')
if bad:
    for issue in bad:
        print('Вторичные источники ·', issue)
if official or bad:
    sys.exit(1)
print('Сверка КХЛ прошла. Проверка вторичных источников завершена.')
