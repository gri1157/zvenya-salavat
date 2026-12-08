import sys, re
sys.path.insert(0, ".github/server"); import api
for k in ("toros", "tolpar"):
    L = api.text_lines(api.fetch(api.SE + api.TEAMS[k]["tag"]))
    idx = [i for i in range(len(L)) if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", L[i])]
    print("SCHED", k, len(idx))
    for a, b in zip(idx, idx[1:] + [idx[-1] + 12]):
        print(" | ".join(L[a:min(b, a + 12)]))
