import os, sys, re, tempfile, time
os.environ["ZV_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, ".github/server")
import api


def get(u, n=3):
    for i in range(n):
        try:
            return api.fetch(u)
        except Exception as e:
            print("  ERR", u, e)
            time.sleep(5)
    return ""


h = get("https://text.mhl.khl.ru/")
i = h.find("Список онлайн")
print("RAW", re.sub(r"\s+", " ", h[i:i + 2500])[:2500])
links = list(dict.fromkeys(re.findall(r'href="([^"#]+)"', h)))
print("LINKS", [l for l in links if not l.endswith(".html")][:80])
for u in ("https://text.mhl.khl.ru/?date=2026-12-13", "https://text.mhl.khl.ru/?d=13.12.2026", "https://text.mhl.khl.ru/13.12.2026/",
          "https://text.mhl.khl.ru/?day=13&month=12&year=2026"):
    g = get(u, 1)
    L = api.text_lines(g)
    print("TRY", u, len(g), " | ".join(L[:8])[:200], "| Толпар:", [" | ".join(L[max(0, j - 3):j + 4]) for j, s in enumerate(L) if "Толпар" in s][:2])
