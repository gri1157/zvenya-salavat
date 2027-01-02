"""Локальная диагностика Linux. Только числа и фиксированные категории, без команд и PID."""
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

PROC = Path("/proc")
CATEGORIES = {"caddy", "git", "git-remote-http", "gzip", "tesseract", "ffmpeg", "cron",
              "python", "python3", "node", "systemd", "journald", "apt", "dpkg"}
_board_lock = threading.Lock()
_board = {}


def matchdays_sample(started, prepared, unchanged):
    """Только время в API, без передачи от прокси до клиента и ожидания в очереди."""
    ended = time.monotonic()
    with _board_lock:
        _board["requests"] = _board.get("requests", 0) + 1
        _board["unchanged"] = _board.get("unchanged", 0) + int(unchanged)
        for key, seconds in (("prepare_max_ms", prepared - started), ("write_max_ms", ended - prepared)):
            _board[key] = max(_board.get(key, 0), round(1000 * seconds, 2))


def matchdays_interval():
    with _board_lock:
        result = _board.copy()
        _board.clear()
        return result


def snapshot(proc=PROC):
    # Счётчики в тиках. guest и guest_nice уже учтены в user и nice.
    with (proc / "stat").open() as f:
        ticks = list(map(int, f.readline().split()[1:9]))
    procs = {}
    for path in proc.glob("[0-9]*/stat"):
        try:
            head, tail = path.read_bytes().decode("ascii", "replace").rsplit(")", 1)
            fields = tail.split()
            pid = int(path.parent.name)
            name = head.partition("(")[2]
            if pid == os.getpid():
                name = "bot"
            elif name not in CATEGORIES:
                name = "other"
            # PID и момент старта нужны только в памяти для сравнения соседних замеров.
            procs[pid, fields[19]] = (name, int(fields[11]) + int(fields[12]))
        except (OSError, ValueError, IndexError):
            continue  # процесс мог завершиться
    times = os.times()
    return (sum(ticks), ticks[3] + ticks[4], procs, times.children_user + times.children_system)


def usage(old, new, hz):
    total = new[0] - old[0]
    if total <= 0:
        return {}
    def percent(ticks):
        return round(min(100, max(0, 100 * ticks / total)), 1)
    by_name = {}
    for key, (name, ticks) in new[2].items():
        if key in old[2]:
            by_name[name] = by_name.get(name, 0) + ticks - old[2][key][1]
    top = sorted(by_name, key=by_name.get, reverse=True)[:5]
    return dict(cpu=percent(total - (new[1] - old[1])),
                children=percent((new[3] - old[3]) * hz),
                top={n: percent(by_name[n]) for n in top if percent(by_name[n])})


def memory(proc=PROC, base=Path("/sys/fs/cgroup")):
    out = {}
    try:
        for line in (proc / "self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                out["rss_kib"] = int(line.split()[1])
        group = next(l[3:] for l in (proc / "self/cgroup").read_text().splitlines() if l.startswith("0::"))
        if ".." in Path(group).parts:
            return out
        root = base / group.lstrip("/")
        for key in ("current", "max", "peak"):
            p = root / ("memory." + key)
            if p.exists():
                v = p.read_text().strip()
                out[key] = int(v) if v != "max" else None
        for line in (root / "memory.events").read_text().splitlines():
            key, val = line.split()
            if key in ("max", "oom", "oom_kill"):
                out["events_" + key] = int(val)
    except (OSError, ValueError, StopIteration, IndexError):
        pass  # В старых ядрах и cgroup v1 может быть только RSS.
    return out


def record(folder, when, row):
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / (when.date().isoformat() + ".jsonl")
    if not path.exists():
        files = sorted(p for p in folder.iterdir() if re.fullmatch(r"\d{4}-\d\d-\d\d\.jsonl", p.name))
        for old in files[:-13]:
            old.unlink()
    line = (json.dumps(dict(at=when.isoformat(timespec="seconds"), **row), separators=(",", ":")) + "\n").encode()
    with os.fdopen(os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "ab") as f:
        if os.fstat(f.fileno()).st_size + len(line) <= 2 * 1024 * 1024:
            f.write(line)


def watch(data, zone):
    if not sys.platform.startswith("linux"):
        return
    old = None
    failed = False
    while True:
        try:
            new = snapshot()
            row = usage(old, new, os.sysconf("SC_CLK_TCK")) if old else {}
            old = new
            board = matchdays_interval()
            if board:
                row["matchdays"] = board
            record(Path(data) / "runtime-history", datetime.now(zone), dict(row, memory=memory()))
            failed = False
        except Exception as exc:
            if not failed:
                print("История нагрузки:", type(exc).__name__, file=sys.stderr)
            failed = True
        time.sleep(30)
