"""Локальная копия исходников. Не обращается к сети и не меняет репозиторий."""
import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile


def git(*args):
    return subprocess.check_output(["git", *args])


def collect(ref, extra):
    if ref:
        if extra:
            raise SystemExit("--include доступен только для локального варианта")
        commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
        with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit))) as z:
            files = {f.filename: (z.read(f), bool((f.external_attr >> 16) & 0o111))
                     for f in z.infolist() if not f.is_dir()}
        return commit, files
    paths = {os.fsdecode(n) for n in git("ls-files", "-z").split(b"\0") if n}
    unknown = {os.fsdecode(n) for n in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if n}
    if set(extra) - unknown:
        raise SystemExit("Проверьте --include. Укажите только новые файлы внутри проекта.")
    if unknown - set(extra):
        print("Не вошли новые файлы:", ", ".join(sorted(unknown - set(extra))), file=sys.stderr)
    files = {}
    for name in sorted(paths.union(extra)):
        path = Path(name)
        if path.is_symlink() or Path.cwd() not in path.resolve().parents:
            raise SystemExit(f"Проверьте ссылку {name}")
        if path.is_file():
            files[name] = (path.read_bytes(), bool(path.stat().st_mode & 0o111))
    return "local", files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", help="коммит или тег для сохранения")
    parser.add_argument("--include", action="append", default=[], help="новый проверенный файл")
    parser.add_argument("--out", type=Path, help="каталог вне репозитория")
    args = parser.parse_args()
    out = args.out
    if not out:
        parent = Path.home() / "Desktop" / "Звенья Салавата"
        if sys.platform != "darwin" or not parent.is_dir():
            parser.error("Папка Mac не подключена. Укажите --out и передайте архив пользователю.")
        out = parent / "Резервные копии"
    out = out.expanduser().resolve()
    root = Path(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip())
    os.chdir(root)
    if root == out or root in out.parents:
        parser.error("Выберите папку вне репозитория")
    source, files = collect(args.ref, args.include)
    for name in files:
        p = PurePosixPath(name)
        if (p.is_absolute() or ".." in p.parts or "\n" in name or p.name.startswith(".env")
                or p.suffix in {".pem", ".key", ".p12", ".sqlite", ".db"}
                or p.name in {"subs.json", "sent.json", "chatmeta.json", "botlog.json", "credentials.json"}
                or re.fullmatch(r"chat-(?:toros-|tolpar-)?\d{4}-\d{2}-\d{2}\.json", p.name)):
            raise SystemExit(f"Отказ копировать {name}")
    for name in ("index.html", ".github/server/api.py", "CHANGELOG.md"):
        if name not in files:
            raise SystemExit("Отсутствует " + name)
    version = re.search(rb'const APP_VERSION="(\d+\.\d+\.\d+)"', files["index.html"][0])[1].decode()
    files["VERSION.txt"] = (f"Звенья Салавата {version}\n{source}\n".encode(), False)
    checks = "".join(f"{hashlib.sha256(files[n][0]).hexdigest()}  {n}\n" for n in sorted(files)).encode()
    files["SHA256SUMS"] = (checks, False)
    digest = hashlib.sha256(checks).hexdigest()[:12]
    name = f"zvenya-{version}-{source[:8]}-{digest}"
    out.mkdir(parents=True, exist_ok=True)
    target = out / (name + ".zip")
    if not target.exists():
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for n, (data, executable) in sorted(files.items()):
                entry = zipfile.ZipInfo(name + "/" + n)
                entry.create_system = 3
                entry.external_attr = (0o100755 if executable else 0o100644) << 16
                z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        if z.testzip() or len(z.infolist()) != len(files):
            raise SystemExit("Файл повреждён или неполон")
        for n, (data, _) in files.items():
            if z.read(name + "/" + n) != data:
                raise SystemExit("Проверка не пройдена для " + n)
    print(target)


if __name__ == "__main__":
    main()
