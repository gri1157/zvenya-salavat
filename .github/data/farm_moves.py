"""Игроки «Салавата» в составе «Тороса» → отметка «в Торосе» в составе «Салавата» (INJ для полевых, GINJ для вратарей).
Запуск: python3 .github/data/farm_moves.py index.html [https://сервер | ответ.json] [--dry]
Источник — /api/public/teams сервера, поле toros.from_sal: кого сервер увидел в заявке «Тороса» на матч
(онлайн-трансляция ВХЛ) и кто с тех пор не играл за «Салават». Только добавляет и обновляет отметки, ничего не удаляет:
когда игрок снова сыграет за «Салават», его отметку уберёт add_game.py.
Сервер не отвечает — ничего не меняет и выходит с кодом 0 (статистика фарм-клубов важнее)."""
import json, re, sys, urllib.request

MARK = 'в Торосе'


def jdump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


def const(h, name):
    i = h.find('const %s=' % name)
    if i < 0: raise SystemExit('нет константы ' + name)
    st = i + len('const %s=' % name)
    v, end = json.JSONDecoder().raw_decode(h, st)
    return v, st, end


def goalies(h):
    """Имена вратарей из const G=[{n:..,name:"…",…}] (объекты JS, не JSON)."""
    i = h.find('const G=[')
    j = h.find('\nconst ', i + 1)
    return set(re.findall(r'\bname:"([^"]+)"', h[i:j])) if i >= 0 else set()


def note(x):
    y, m, d = x['d'].split('-')
    return 'в составе «Тороса» на матч с «%s» %d.%d (онлайн-трансляция ВХЛ)' % (x['o'], int(d), int(m))


def apply(h, from_sal):
    """Новый текст index.html и список изменений."""
    raw = {r[1] for r in const(h, 'RAW')[0] if r[1]}
    gk = goalies(h)
    done = []
    for c, names in (('INJ', raw - gk), ('GINJ', gk)):
        m, st, end = const(h, c)
        ch = False
        for x in from_sal:
            n = x.get('name')
            if n not in names or (m.get(n) or [''])[0] == MARK:
                continue
            m[n] = [MARK, note(x)]
            ch = True
            done.append('%s: %s — %s' % (c, n, m[n][1]))
        if ch:
            h = h[:st] + jdump(m) + h[end:]
    return h, done


def main():
    a = [x for x in sys.argv[1:] if x != '--dry']
    path, src = a[0], (a[1] if len(a) > 1 else open('.github/server/host.txt').read().strip())
    try:
        if src.startswith('http'):
            with urllib.request.urlopen(src.rstrip('/') + '/api/public/teams', timeout=30) as r:
                j = json.loads(r.read())
        else:
            j = json.load(open(src, encoding='utf-8'))
    except Exception as e:
        print('сервер не ответил (%s) — отметки «в Торосе» не трогаю' % e)
        return
    fs = ((j or {}).get('toros') or {}).get('from_sal') or []
    h = open(path, encoding='utf-8').read()
    out, done = apply(h, fs)
    print('\n'.join(done) if done else 'новых игроков «Салавата» в составе «Тороса» нет (сервер: %d)' % len(fs))
    if done and '--dry' not in sys.argv:
        open(path, 'w', encoding='utf-8').write(out)


if __name__ == '__main__':
    main()
