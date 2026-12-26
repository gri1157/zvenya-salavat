"""Представление матчевой рассылки. Без сети, таймеров и доступа к получателям."""


def _units(text):
    # Telegram задаёт границы entity в единицах UTF-16, в том числе после эмодзи.
    return len(text.encode("utf-16-le")) // 2


class Notice(str):
    """Стабильный текст для сверки с сохранённым протоколом и отдельный вид для Telegram."""

    def __new__(cls, original, body, entities):
        obj = super().__new__(cls, original)
        obj.body, obj.entities = body, entities
        return obj


def payload(params):
    """Один запрос, без parse_mode. Данные игроков не становятся разметкой."""
    for field, key, limit in (("text", "entities", 4096), ("caption", "caption_entities", 1024)):
        value = params.get(field)
        if isinstance(value, Notice):
            if len(value.body) > limit:
                return dict(params, **{field: str(value)})
            return dict(params, **{field: value.body, key: value.entities})
    return params


def note(text, suffix):
    if not suffix:
        return text
    if not isinstance(text, Notice):
        return text + suffix
    return Notice(str(text) + suffix, text.body + suffix, text.entities)


class Card:
    def __init__(self, icon, title):
        self.lines, self.entities, self.size = [], [], 0
        self.quote = None
        self.line(f"{icon} {title}", bold=title)

    def line(self, text, bold=False):
        text = str(text)
        if self.lines:
            self.size += 1
        if bold and text:
            part = text if bold is True else bold
            start = self.size + _units(text[:text.index(part)])
            self.entities.append(dict(type="bold", offset=start, length=_units(part)))
        self.size += _units(text)
        self.lines.append(text)
        return self

    def blank(self):
        return self.line("")

    def row(self, value, title):
        return self.line(f"{value} {title}", bold=str(value))

    def teams(self, home, away):
        return self.line(home).line(away)

    def score(self, home, away, h, a):
        return self.row(h, home).row(a, away)

    def fold(self, title):
        self.blank()
        self.quote = self.size + 1
        return self.line(title, bold=True)

    def build(self, original, tail=""):
        entities = list(self.entities)
        if self.quote is not None:
            entities.append(dict(type="expandable_blockquote", offset=self.quote, length=self.size - self.quote))
            entities.sort(key=lambda e: (e["offset"], -e["length"]))
        # Даже длинный итог остаётся одним сообщением.
        body = "\n".join(self.lines) + ("\n\n" + tail if tail else "")
        return Notice(original, body, entities if len(entities) <= 100 else [])

    def clock(self, seconds):
        if seconds > 3600:
            period, inside = "Овертайм", seconds - 3600
        else:
            n = max(1, (seconds - 1) // 1200 + 1)
            period, inside = f"{n}-й период", seconds - (n - 1) * 1200
        return self.row(clock(seconds), "Время матча").row(clock(inside), period)

    def stats(self, values, fields):
        for k, icon, label in fields:
            pair = values.get(k)
            if not pair or all(v is None for v in pair):
                continue
            left, right = ("—" if v is None else str(v) for v in pair)
            score = left.rjust(2, " ") + ":" + right.ljust(2, " ")
            if k == "fo":
                label = "Выиграно вбрасываний"
            if icon == "🛡":
                icon = "🛡️"
            self.line(f"{icon} {score} {label}", bold=score)
        return self

    def periods(self, scores):
        if scores:
            self.blank().line("Счёт после периодов", bold=True)
            for period, (h, a) in scores:
                self.row(f"{h}:{a}", period)
        return self

    def by_period(self, details, fields):
        details = [(p, stats) for p, stats in details if stats]
        if details:
            if self.quote is None:
                self.fold("По периодам")
            else:
                self.blank().line("По периодам", bold=True)
            for i, (period, stats) in enumerate(details):
                if i:
                    self.blank()
                self.line(period, bold=True).stats(stats, fields)
        return self

    def goals(self, events):
        if events:
            self.fold("Голы и передачи")
            for i, (score, seconds, side, who, assists) in enumerate(events):
                if i:
                    self.blank()
                when = clock(seconds) + "  ·  " if seconds else ""
                self.row(score, when + side)
                if who:
                    self.line(who, bold=True)
                for name in assists:
                    self.line("  ↳ " + name)
        return self


def clock(seconds):
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def goal(original, title, board, who, assists, t, fallback=""):
    card = Card("🚨", title).score(*board)
    if who:
        card.blank().line("🏒 " + who, bold=who)
    if assists:
        card.blank().line("Передачи", bold=True)
        for name in assists:
            card.line(name)
    if t:
        card.blank().clock(t)
    elif fallback:
        card.blank().line(fallback)
    return card.build(original)


def penalty(original, side, pen, context=""):
    card = Card("⛔", "Удаление")
    if side:
        card.line(f"«{side}»")
    if context:
        card.line(context)
    card.blank().line(pen.get("who") or "Командный штраф", bold=True)
    if pen.get("served") and pen["served"] != pen.get("who"):
        card.line("Отбывает " + pen["served"])
    if pen.get("why"):
        card.line(pen["why"])
    card.blank()
    if pen.get("min"):
        card.row(f"{pen['min']} мин", "Штраф")
    if pen.get("t"):
        card.clock(pen["t"])
    return card.build(original)
