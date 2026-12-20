"""Плановый перезапуск через systemd. Номер запущенной версии меняется только при старте."""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from functools import wraps
from pathlib import Path


def sources(root):
    # Нужны и модули, которые импортируются только при появлении состава или ролика.
    for p in sorted(root.glob("*.py")):
        if not p.name.startswith(("test_", "probe")) and p.name not in ("botcheck.py", "nat_snapshot.py"):
            yield p


def stamp(root):
    return tuple((p.name, hashlib.sha256(p.read_bytes()).digest()) for p in sources(root))


def preflight(root, page, version):
    """Проверяем в установленном Python, без токена, боевых журналов и запуска фоновых потоков."""
    for p in sources(root):
        compile(p.read_bytes(), p.name, "exec")
    with tempfile.TemporaryDirectory() as scratch:
        cmd = [sys.executable, "-B", "-c", "import api, sys; sys.exit(api.RUN_VERSION != sys.argv[1])", version]
        subprocess.run(cmd, cwd=str(root), env={"ZV_DATA": scratch, "ZV_PAGE": os.path.abspath(page),
                                               "PYTHONPYCACHEPREFIX": scratch},
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=15)


class Watch:
    def __init__(self, lock, root=None):
        self.lock = lock
        self.root = root or Path(__file__).resolve().parent
        self.running = stamp(self.root)
        self.active = 0
        self.pending = None
        self.status = {"state": "current"}

    def work(self, fn):
        """Учитываем целую операцию, включая запись квитанций после последнего ответа Telegram."""
        @wraps(fn)
        def protected(*args, **kwargs):
            with self.lock:
                self.active += 1
            try:
                return fn(*args, **kwargs)
            finally:
                with self.lock:
                    self.active -= 1
        return protected

    def mark(self, state, now):
        since = self.status.get("since") if self.status["state"] == state else None
        self.status = {"state": state, "since": since or int(now), "checked": int(now)}
        return state

    def problem(self, now):
        """При штатном ожидании финала тревогу не поднимаем."""
        info = self.status
        if info["state"] == "invalid":
            return "новая версия не прошла проверку"
        if now - info.get("checked", now) > 300:
            return "нет проверок версии больше пяти минут"
        if info["state"] in ("checking", "busy") and now - info["since"] > 600:
            return "обновление ожидает дольше десяти минут"
        return ""

    def poll(self, api, now):
        try:
            version = api.page_version()
            if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", version or ""):
                self.pending = None
                return self.mark("invalid", now)
            candidate = (version, stamp(self.root))
            if candidate == (api.RUN_VERSION, self.running):
                self.pending = None
                return self.mark("current", now)
            # git обновляет файлы последовательно. Дождаться одного и того же комплекта два раза.
            if self.pending != candidate:
                self.pending = candidate
                return self.mark("checking", now)
            with self.lock:
                hold = self.hold(api)
                if hold:
                    return self.mark(hold, now)
            if candidate[1] != self.running:
                preflight(self.root, api.PAGE, version)
            if candidate != (api.page_version(), stamp(self.root)):
                self.pending = None
                return self.mark("checking", now)
            # Во время проверки могла начаться игра, обработка вебхука или рассылка.
            with self.lock:
                hold = self.hold(api)
                if hold:
                    return self.mark(hold, now)
                os._exit(0)  # Restart=always. Данные, подписки и очереди остаются на диске.
        except (OSError, SyntaxError, ValueError, subprocess.SubprocessError) as exc:
            if self.status["state"] != "invalid":
                print("Обновление бота отложено:", type(exc).__name__, file=sys.stderr)
            return self.mark("invalid", now)

    def hold(self, api):
        if api.LIVE.get("on") and not api.LIVE.get("fin"):
            return "match"
        if any(t.get("on") and not t.get("fin") and t.get("period") for t in api.TL.values()):
            return "match"
        if self.active or api.goal_auto.collecting():
            return "busy"
        return None
