"""Build the web page from the self-contained collector/backup source. Python 3.8+, no network."""
import base64
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path


def split(source):
    parts = {}

    def take(name, start, end, replacement=""):
        nonlocal source
        if source.count(start) != 1:
            raise ValueError("missing or ambiguous source: " + name)
        left = source.index(start)
        right = source.index(end, left + len(start))
        parts[name] = source[left:right]
        source = source[:left] + replacement + source[right:]

    take("dynamics", "function initDynamics(host){", "\n// ===== Pro · Матч → Тактика")
    take("tactics", "function initTactics(){", "\n/* GOAL_PRO_BEGIN */")
    take("rules", "const REGT=", "\nconst REG=")
    take("shots", "const SHOT_MAP=", "\n", "const SHOT_MAP={};")
    shots = json.loads(parts["shots"][len("const SHOT_MAP="):].strip().rstrip(";"))
    if not isinstance(shots, dict):
        raise ValueError("invalid SHOT_MAP")
    parts["shots"] = "Object.assign(SHOT_MAP," + parts["shots"][len("const SHOT_MAP="):].strip().rstrip(";") + ");"

    # The simulation and national roster use columns 0..9. Only the leaders and
    # their self-checks need hits, blocks and the league reference in the tail.
    take("leaders", "const LGS=", "\n", "/* LGS_CORE */")
    rows = json.loads(parts["leaders"][len("const LGS="):].strip().rstrip(";"))
    if not rows or not all(isinstance(row, list) and len(row) >= 10 for row in rows):
        raise ValueError("invalid LGS")
    core = json.dumps([row[:10] for row in rows], ensure_ascii=False, separators=(",", ":"))
    source = source.replace("/* LGS_CORE */", "const LGS=" + core.replace("</", "<\\/") + ";")
    tail = json.dumps([row[10:] for row in rows], ensure_ascii=False, separators=(",", ":"))
    parts["leaders"] = tail + ".forEach((v,i)=>LGS[i].splice(10,Infinity,...v));LEADB=null;"
    if source.count("const ZV_PARTS={};") != 1:
        raise ValueError("missing web loader")
    return source, parts


def publish(src, out):
    source, parts = split(src.read_text(encoding="utf8"))
    manifest = {}
    for name, code in parts.items():
        body = (code + "\n;delete ZV_PARTS." + name + ";\n").encode()
        checksum = hashlib.sha256(body)
        path = "zv-" + name + "-" + checksum.hexdigest()[:24] + ".js"
        manifest[name] = ["/" + path, "sha256-" + base64.b64encode(checksum.digest()).decode()]
        dest = out / path
        if dest.is_file() and dest.read_bytes() == body:
            continue
        with tempfile.NamedTemporaryFile(dir=out, delete=False) as f:
            f.write(body)
        try:
            os.chmod(f.name, 0o644)
            os.replace(f.name, dest)
        finally:
            Path(f.name).unlink(missing_ok=True)
    return source.replace("const ZV_PARTS={};", "const ZV_PARTS=" + json.dumps(manifest, separators=(",", ":")) + ";")


if __name__ == "__main__":
    sys.stdout.buffer.write(publish(Path(sys.argv[1]), Path(sys.argv[2])).encode())
