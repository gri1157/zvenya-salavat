#!/usr/bin/env python3
"""Улучшения Lite для обычного болельщика — накладываются на свежий index.html.

Запуск:  python3 .github/lite/apply_lite.py index.html [--bump]
  --bump  поднять APP_VERSION (последнее число +1) и дописать строку в CHANGELOG.md —
          нужно только при переносе в main (проверка version.py в PR требует новую версию).

Меняется только то, что видит болельщик в режиме Lite (UI==="lite" или .lite-only),
плюс одна общая плитка таблицы. Данные (GAMES, TEAMS, CAL, KP …), расчёты, Pro,
бот и сервер не трогаются. Если код в нужном месте изменился, скрипт останавливается
и ничего не записывает — значит, правку надо обновить под новую версию.
Повторный запуск на уже изменённом файле ничего не ломает: он сообщает «уже применено».
"""
import json, re, sys

path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
BUMP = "--bump" in sys.argv
s = open(path, encoding="utf-8").read()
MARK = "/* lite-fan v1 */"
if MARK in s:
    print("apply_lite: уже применено, ничего не меняю")
    sys.exit(0)

done = []
def sub(name, old, new, count=1, within=None):
    """Заменить old на new ровно count раз (во всём файле или внутри функции within)."""
    global s
    if within:
        a = s.find(within)
        if a < 0:
            sys.exit(f"apply_lite: не найдена функция {within!r} ({name})")
        b = s.find("\nfunction ", a + 10)
        seg = s[a:b]
        n = seg.count(old)
        if n != count:
            sys.exit(f"apply_lite: {name}: ожидалось {count}, найдено {n}: {old[:80]!r}")
        s = s[:a] + seg.replace(old, new) + s[b:]
    else:
        n = s.count(old)
        if n != count:
            sys.exit(f"apply_lite: {name}: ожидалось {count}, найдено {n}: {old[:80]!r}")
        s = s.replace(old, new)
    done.append(name)

# 0. Метка и стили Lite
sub("стили",
    '[data-ui="lite"] .pro-only,[data-ui="pro"] .lite-only{display:none!important}',
    '[data-ui="lite"] .pro-only,[data-ui="pro"] .lite-only{display:none!important}\n'
    + MARK + '\n'
    '[data-ui="lite"] #leadTable .xc:not(.on){display:none}')

# 1. «Моя игра»: понятный заголовок без терминов Pro
sub("заголовок «Моей игры»",
    '<h2 class="gm-title">Моя игра: кто лучший генменеджер, тренер и агент</h2>',
    '<h2 class="gm-title">${UI==="lite"?"Моя игра: угадай счёт и состав":"Моя игра: кто лучший генменеджер, тренер и агент"}</h2>')

# 2. «Сыгранность» → «голов вместе»
sub("метка сыгранности",
    'if(ch)tags.push(T("chem",`сыгранность ${ch}`,"tag ok"));',
    'if(ch)tags.push(T("chem",UI==="lite"?`голов вместе: ${ch}`:`сыгранность ${ch}`,"tag ok"));')
sub("метка сыгранности (пятёрки Lite)",
    '<div class="meta">${ch?T("chem",`сыгранность ${ch}`,"tag ok"):""}</div>',
    '<div class="meta">${ch?T("chem",`голов вместе: ${ch}`,"tag ok"):""}</div>')
sub("пояснение к пятёркам",
    '<b>Сыгранность</b> — сколько раз игроки пятёрки вместе участвовали в голе в этом сезоне. Красная рамка — игрок сейчас недоступен. Зажми',
    '<b>Голов вместе</b> — сколько раз игроки пятёрки вместе участвовали в голе в этом сезоне. Красная рамка — игрок сейчас недоступен. Зажми')

# 3. Кнопки состава простыми словами
sub("кнопки состава",
    'document.getElementById("toMineBtn").textContent=board==="mine"?"Начать заново с модели":"Править этот вариант";',
    'document.getElementById("toMineBtn").textContent=UI==="lite"?(board==="mine"?"Начать заново":"Изменить этот состав"):(board==="mine"?"Начать заново с модели":"Править этот вариант");\n'
    '  document.getElementById("openCode").textContent=UI==="lite"?"Открыть состав друга":"Открыть по коду";')
sub("подсказка к составу по коду",
    'Чтобы поправить его, нажми «Править этот вариант».`',
    'Чтобы поправить его, нажми «${UI==="lite"?"Изменить этот состав":"Править этот вариант"}».`')
sub("подсказка к коду",
    'Друг открывает приложение и жмёт «Открыть по коду».</p>',
    'Друг открывает приложение и жмёт «${UI==="lite"?"Открыть состав друга":"Открыть по коду"}».</p>')

# 4. Таблица: поражения так же, как в таблице (П + ПО), без противоречия
sub("плитка «Очки»",
    '<span>${me.gp-me.w} ${pl(me.gp-me.w,["поражение","поражения","поражений"])}</span></small>',
    '<span>${me.gp-me.w} ${pl(me.gp-me.w,["поражение","поражения","поражений"])}</span>${me.otl?`, <span>${me.otl} из них — в овертайме или по буллитам</span>`:""}</small>')

# 5. Лидеры КХЛ в Lite: только главные колонки + выбранный показатель; источники — по нажатию
L = "function renderLeaders("
sub("заголовок колонки (параметр)", 'const H=(k,l,term)=>`<th class="${k===ldCat?"on":""}"', 'const H=(k,l,term,x)=>`<th class="${k===ldCat?"on":""}${x?" xc":""}"', within=L)
for k, lab, term in [("pm", "+/-", "pm"), ("sog", "Бр", "sog"), ("hit", "Сил", "hits"), ("blk", "Бл", "blk"), ("toi", "ИВ", "toi")]:
    sub(f"колонка {lab}", f'H("{k}","{lab}","{term}")', f'H("{k}","{lab}","{term}",1)', within=L)
for k in ["pm", "sog", "hit", "blk", "toi"]:
    sub(f"ячейка {k}", f'<td class="${{c("{k}")}}">', f'<td class="${{c("{k}")}} xc">', within=L)
sub("вратари: Мин", '<th>Мин</th>', '<th class="xc">Мин</th>', within=L)
sub("вратари: Пш", '<th>Пш</th>', '<th class="xc">Пш</th>', within=L)
sub("вратари: Бр", 'H("sa","Бр")', 'H("sa","Бр",0,1)', within=L)
sub("вратари: «0»", 'H("so","«0»")', 'H("so","«0»",0,1)', within=L)
sub("вратари: ячейка Мин", '<td>${minsS(x.sec)}</td>', '<td class="xc">${minsS(x.sec)}</td>', within=L)
sub("вратари: ячейка Бр", '<td class="${ldCat==="sa"?"on":""}">${x.sa}</td>', '<td class="${ldCat==="sa"?"on":""} xc">${x.sa}</td>', within=L)
sub("вратари: ячейка Пш", '<td>${x.ga}</td>', '<td class="xc">${x.ga}</td>', within=L)
sub("вратари: ячейка «0»", '<td class="${ldCat==="so"?"on":""}">${x.so}</td>', '<td class="${ldCat==="so"?"on":""} xc">${x.so}</td>', within=L)
sub("источники лидеров",
    '<p class="note">${note}</p>',
    '${UI==="lite"?`<details class="more"><summary>Откуда цифры</summary><p class="note">${note}</p></details>`:`<p class="note">${note}</p>`}',
    within=L)

# 6. Английские переводы новых фраз
EN = {
    "Моя игра: угадай счёт и состав": "My game: guess the score and the lineup",
    "голов вместе⟦X⟧": "goals together⟦X⟧",  # двоеточие и число склеиваются в ⟦X⟧ (TR_RUN)
    "Голов вместе": "Goals together",
    "Изменить этот состав": "Edit this lineup",
    "Начать заново": "Start over",
    "Открыть состав друга": "Open a friend's lineup",
    "Код состава. Друг открывает приложение и жмёт «Открыть состав друга».": "Lineup code. Your friend opens the app and taps \"Open a friend's lineup\".",
    "Состав по коду⟦X⟧Чтобы поправить его, нажми «Изменить этот состав».": "Lineup by code⟦X⟧To edit it, tap \"Edit this lineup\".",
    "⟦X⟧из них — в овертайме или по буллитам": "⟦X⟧of them in overtime or a shootout",
    "Откуда цифры": "Where the numbers come from",
}
_i = s.find("const I18N={")
I18N_SRC = s[_i:s.find("\n", _i)]  # словарь — одна строка; ищем существующие ключи только в нём
add = ",".join(f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v, ensure_ascii=False)}" for k, v in EN.items()
               if f"{json.dumps(k, ensure_ascii=False)}:" not in I18N_SRC)
sub("переводы", "const I18N={", "const I18N={" + add + ("," if add else ""))

if BUMP:
    m = re.search(r'const APP_VERSION="(\d+)\.(\d+)\.(\d+)"', s)
    if not m:
        sys.exit("apply_lite: не найдена APP_VERSION")
    new = f"{m.group(1)}.{m.group(2)}.{int(m.group(3)) + 1}"
    s = s[:m.start()] + f'const APP_VERSION="{new}"' + s[m.end():]
    ch = open("CHANGELOG.md", encoding="utf-8").read()
    line = (f"- **v{new}** — Lite понятнее болельщику: «Моя игра: угадай счёт и состав»; в пятёрках «голов вместе» вместо «сыгранности»; "
            "кнопки «Изменить этот состав» и «Открыть состав друга»; в таблице видно, сколько поражений в овертайме и по буллитам; "
            "в лидерах КХЛ только главные колонки и выбранный показатель, источники — по нажатию «Откуда цифры». Pro не менялся.\n")
    i = ch.find("\n- **v")
    ch = ch[:i + 1] + line + ch[i + 1:]
    open("CHANGELOG.md", "w", encoding="utf-8").write(ch)
    done.append(f"версия {new}")

open(path, "w", encoding="utf-8").write(s)
print("apply_lite: готово —", "; ".join(done))
