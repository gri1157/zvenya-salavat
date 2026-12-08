import subprocess, sys
for a in [("2026-12-07", "Химик", "toros"), ("2026-12-06", "x", "tolpar"), ("2026-12-12", "Беларусь", "nat")]:
    print("=====", a)
    r = subprocess.run([sys.executable, ".github/server/probe.py", *a], capture_output=True, text=True, timeout=300)
    print(r.stdout[-3000:], r.stderr[-800:], "exit", r.returncode)
