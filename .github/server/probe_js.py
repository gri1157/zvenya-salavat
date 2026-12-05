import gzip, os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{sys.argv[1]}/")
for u in sorted(set(re.findall(r'<script[^>]*src="([^"]+\.js[^"]*)"', page))):
    if "matchcenter" in u or "main-" in u or "_app" in u:
        full = ("https:" + u) if u.startswith("//") else (api.SE + u) if u.startswith("/") else u
        js = api.fetch(full)
        name = re.sub(r"[^A-Za-z0-9]+", "_", u.split("/")[-1])[:40]
        with gzip.open(f"js-{name}.gz", "wb") as f:
            f.write(js.encode("utf8"))
        print("сохранён", name, len(js))
