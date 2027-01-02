"""Однократная миграция штатной установки. Запускать из проверенной копии от root с python3 -I."""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path


UNIT = "zvenya-api.service"
BASE = Path("/sys/fs/cgroup")
SITE = Path("/etc/caddy/zvenya.caddy")
MAIN = Path("/etc/caddy/Caddyfile")
LIMIT = Path("/etc/systemd/system/zvenya-api.service.d/90-zvenya-resources.conf")
OLD = "    reverse_proxy 127.0.0.1:18787\n"
NEW = """    reverse_proxy 127.0.0.1:18787 {
      lb_try_duration 6s
      lb_try_interval 100ms
      lb_retry_match {
        method GET HEAD
      }
    }
"""
OVERRIDE = "[Service]\nMemoryMax=320M\nRestartSec=1\n"


def command(*args):
    return subprocess.check_output(args, text=True, timeout=30,
                                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}).strip()


def prop(key):
    return command("systemctl", "show", UNIT, "-p", key, "--value")


def replace(path, text):
    if text is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(mode=0o755, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(text.encode())
    try:
        if path.exists():
            st = path.stat()
            os.chown(tmp, st.st_uid, st.st_gid)
            tmp.chmod(st.st_mode & 0o777)
        else:
            tmp.chmod(0o644)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def migrate(undo=False):
    if SITE.is_symlink() or LIMIT.is_symlink() or not any(
            s.strip() in ("import zvenya.caddy", "import /etc/caddy/zvenya.caddy")
            for s in MAIN.read_text().splitlines()):
        raise RuntimeError("Проверить нестандартную конфигурацию Caddy")
    pid = prop("MainPID")
    if not pid.isdigit() or int(pid) <= 0 or prop("ActiveState") != "active":
        raise RuntimeError("Служба не запущена")
    command("systemctl", "is-active", "--quiet", "caddy")
    before = SITE.read_text()
    dropin = LIMIT.read_text() if LIMIT.exists() else None
    if dropin not in (None, OVERRIDE):
        raise RuntimeError("Файл настроек уже занят")
    start, end = (NEW, OLD) if undo else (OLD, NEW)
    if before.count(start) + before.count(end) != 1 or before.count("reverse_proxy") != 1:
        raise RuntimeError("Проверить нестандартную конфигурацию прокси")
    if undo and dropin is None:
        raise RuntimeError("Нет нашей настройки для отката")
    after = before.replace(start, end)
    if not undo and dropin is None and prop("MemoryMax") != str(200 * 1024 * 1024):
        raise RuntimeError("Перед изменением проверить действующий MemoryMax")
    cgroup = prop("ControlGroup")
    if not cgroup.endswith("/" + UNIT) or ".." in Path(cgroup).parts:
        raise RuntimeError("Не определена группа службы")
    group = BASE / cgroup.lstrip("/")
    actual = group / "memory.max"
    current = group / "memory.current"
    if not actual.is_file():
        group = BASE / "memory" / cgroup.lstrip("/")
        actual, current = group / "memory.limit_in_bytes", group / "memory.usage_in_bytes"
    if actual.read_text().strip() != prop("MemoryMax"):
        raise RuntimeError("Расхождение ядра и systemd до применения")
    if undo and int(current.read_text()) >= 160 * 1024 * 1024:
        raise RuntimeError("Недостаточный запас для снижения лимита, отложить откат")
    target = None if undo else OVERRIDE
    try:
        if before != after:
            replace(SITE, after)
            command("caddy", "validate", "--config", str(MAIN), "--adapter", "caddyfile")
            command("systemctl", "reload", "caddy")
        if dropin != target:
            replace(LIMIT, target)
            command("systemctl", "daemon-reload")
        expected = str((200 if undo else 320) * 1024 * 1024)
        if prop("MemoryMax") != expected or not actual.is_file() or actual.read_text().strip() != expected:
            raise RuntimeError("Не подтверждён предел памяти работающей группы")
        if prop("MainPID") != pid:
            raise RuntimeError("Процесс успел смениться")
    except BaseException:
        try:
            if dropin != target and LIMIT.exists() and not undo and int(current.read_text()) >= 160 * 1024 * 1024:
                raise RuntimeError("Не снижать лимит при активной нагрузке. Нужна проверка.")
            if dropin != target:
                replace(LIMIT, dropin)
                command("systemctl", "daemon-reload")
        finally:
            if before != after:
                replace(SITE, before)
                command("systemctl", "reload", "caddy")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("apply", "undo"))
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Требуется административная консоль Timeweb")
    migrate(args.mode == "undo")
    print("Подтверждены лимит и прежний процесс бота")
