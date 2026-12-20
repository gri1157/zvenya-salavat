"""Проверка выпуска без входа и отправок. 0 — норма, 1 — сбой, 2 — требуется проверка."""

import argparse
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PATHS = {"health": "/api/health", "status": "/api/public/status", "owner": "/api/owner/state"}
LIMIT = 2 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_json(stream):
    raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def fetch(opener, base, key):
    # У защищённого адреса проверяем только код, даже если доступ ошибочно открыт.
    try:
        with opener.open(base + PATHS[key], timeout=15) as response:
            code = response.getcode()
            return code, read_json(response) if key != "owner" and code == 200 else {}
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, {}
    except (OSError, HTTPException, ValueError):
        return None, {}


def offline(folder, key):
    try:
        if key == "owner":
            code = (folder / "owner-code.txt").read_text(encoding="ascii").strip()
            return (int(code) if re.fullmatch(r"[1-5][0-9]{2}", code) else None), {}
        with (folder / (key + ".json")).open("rb") as stream:
            return 200, read_json(stream)
    except (OSError, ValueError):
        return None, {}


def collect(folder):
    if folder is not None:
        return {key: offline(folder, key) for key in PATHS}
    try:
        base = (ROOT / ".github/server/host.txt").read_text(encoding="ascii").strip().rstrip("/")
    except (OSError, ValueError):
        base = ""
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", base):
        return {key: (None, {}) for key in PATHS}
    opener = urllib.request.build_opener(NoRedirect())
    return {key: fetch(opener, base, key) for key in PATHS}


def version(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", value):
        return value


def local_version():
    try:
        with (ROOT / "index.html").open(encoding="utf-8") as file:
            match = re.search(r'const APP_VERSION="([^"]+)"', file.read())
        return version(match.group(1)) if match else None
    except (OSError, ValueError):
        return None


def number(value):
    return value if type(value) is int and 0 <= value < 10**10 else None


def flag(value):
    return value if type(value) is bool else None


def batches(rows, started, now):
    """В публичном журнале до 60 рассылок, включая время до рестарта."""
    out = {k: {"rows": 0, "ok": 0, "fail": 0, "none_confirmed": 0} for k in ("since_start", "before_start")}
    out["unclassified"] = 0 if isinstance(rows, list) else None
    if isinstance(rows, list):
        for row in rows:
            t, ok, fail = (number(row.get(k)) if isinstance(row, dict) else None for k in ("t", "ok", "fail"))
            if not started or not t or t > now or ok is None or fail is None:
                out["unclassified"] += 1
                continue
            group = out["since_start" if t >= started else "before_start"]
            group["rows"] += 1
            group["ok"] += ok
            group["fail"] += fail
            group["none_confirmed"] += int(fail > 0 and not ok)
    return out


def summarize(results, expected):
    # В сводку попадают только перечисленные поля известных типов. Не печатаем
    # ответы, исключения, текст рассылок, детали ошибок, имена и адрес сервера.
    codes = {k: results[k][0] for k in PATHS}
    health, status = results["health"][1], results["status"][1]
    page, bot = version(status.get("version")), version(status.get("bot_version"))
    now = number(status.get("now")) or 0
    start = number(status.get("started"))
    started = start if start and start <= now else None
    tg = status.get("telegram_setup")
    tg = tg if isinstance(tg, dict) else {}
    checked = number(tg.get("checked"))
    checks = status.get("checks")
    values = [flag(c.get("ok")) if isinstance(c, dict) else None for c in checks] if isinstance(checks, list) else []
    sent = batches(status.get("sent"), started, now)
    current = sent["since_start"]
    flags = {"health": flag(health.get("ok")), "owner_ready": flag(health.get("owner_ready")),
             "status": flag(status.get("ok")), "webhook": flag(tg.get("webhook")),
             "commands": flag(tg.get("commands")), "backup_today": flag(status.get("backup_today"))}
    if "menu" in tg:
        flags["menu"] = flag(tg["menu"])
    games = number(health.get("games"))
    failures, warnings = [], []
    for key, code in codes.items():
        if code != (403 if key == "owner" else 200):
            (warnings if code is None else failures).append(key + "_http")
    for key, value in flags.items():
        if value is not True:
            (warnings if value is None or key == "backup_today" else failures).append(key)
    if not games:
        warnings.append("games")
    if not started:
        warnings.append("started")
    if not (checked and started and started <= checked <= now):
        warnings.append("telegram_checked")
    if not (expected and page and bot):
        warnings.append("versions_unknown")
    elif page != expected:
        warnings.append("version_mismatch")
    elif bot != page:
        warnings.append("restart_pending")
    if not isinstance(checks, list) or None in values:
        warnings.append("checks_unknown")
    if False in values:
        failures.append("checks_failed")
    sync = status.get("version_sync")
    if isinstance(sync, dict):
        if sync.get("state") == "invalid":
            failures.append("invalid_release")
        elif sync.get("state") != "current" and "restart_pending" not in warnings:
            warnings.append("restart_pending")
    if sent["unclassified"] != 0:
        warnings.append("sent_unknown")
    if current["none_confirmed"]:
        failures.append("batch_without_confirmation")
    elif current["fail"]:
        warnings.append("partial_confirmation")
    return {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "exit_code": 1 if failures else 2 if warnings else 0,
            "failures": failures, "warnings": warnings, "http": codes, "games": games,
            "local_version": expected, "version": page, "bot_version": bot,
            "server_time": now or None, "started": started, "telegram_checked": checked,
            "flags": flags, "checks": {"total": len(values) if isinstance(checks, list) else None,
                                       "failed": values.count(False)}, "sent": sent}


def report(info):
    mark = {True: "да", False: "нет", None: "?"}
    labels = {
        "health": "сервер", "owner_ready": "настройка владельца", "status": "статус",
        "webhook": "вебхук при запуске", "commands": "команды при запуске", "backup_today": "копия за сегодня",
        "health_http": "ответ сервера", "status_http": "ответ статуса", "owner_http": "доступ без входа",
        "games": "календарь", "started": "время запуска", "telegram_checked": "время проверки Telegram",
        "versions_unknown": "неизвестная версия", "version_mismatch": "расхождение с локальной версией",
        "restart_pending": "бот ожидает завершения обновления",
        "menu": "кнопка «Играть»", "invalid_release": "новый выпуск не прошёл проверку",
        "checks_unknown": "неполные проверки", "checks_failed": "ошибки проверок сервера",
        "sent_unknown": "неполный журнал рассылок", "partial_confirmation": "часть отправок без подтверждения",
        "batch_without_confirmation": "есть рассылка без единого подтверждения",
    }
    heading = ["Проверки пройдены", "Есть сбой", "Нужна проверка"][info["exit_code"]]
    print(info["checked_at"], "· архив ·" if info["offline"] else "·", heading)
    print("Версии (локальная / сервер / бот)", " / ".join(
        info[k] or "?" for k in ("local_version", "version", "bot_version")))
    print("Запрос данных владельца без входа · HTTP", info["http"]["owner"] or "?", "· ожидается 403")
    for k, v in info["flags"].items():
        print(labels[k].capitalize(), "—", mark[v])
    if info["checks"]["total"]:
        print("Проверки сервера", info["checks"]["total"], "· с ошибкой", info["checks"]["failed"])
    else:
        print("Дополнительных результатов проверок сервера нет.")
    for key, title in (("since_start", "С запуска"), ("before_start", "До запуска")):
        g = info["sent"][key]
        if g["rows"]:
            print(title, "· рассылок в журнале", g["rows"], "· подтверждено API", g["ok"], "· без подтверждения", g["fail"])
    if not info["sent"]["since_start"]["rows"]:
        print("Нет данных о рассылках с запуска.")
    for key, title in (("failures", "Сбои"), ("warnings", "Проверить")):
        if info[key]:
            print(title, "·", ", ".join(labels[k] for k in info[key]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="сводка в JSON")
    parser.add_argument("--offline", type=Path, metavar="DIR", help="папка с health.json, status.json и owner-code.txt")
    args = parser.parse_args(argv)
    info = summarize(collect(args.offline), local_version())
    info["offline"] = args.offline is not None
    if args.json:
        print(json.dumps(info, ensure_ascii=False, separators=(",", ":")))
    else:
        report(info)
    return info["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
