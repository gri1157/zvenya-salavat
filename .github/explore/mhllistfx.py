import base64, gzip, re, sys, time, os, tempfile
os.environ["ZV_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, ".github/server")
import api
h = ""
for _ in range(4):
    try:
        h = api.fetch("https://text.mhl.khl.ru/"); break
    except Exception as e:
        print("ERR", e); time.sleep(8)
h = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", "", h)
h = re.sub(r"(?s)<!--.*?-->", "", h)
h = re.sub(r"\s+", " ", h)
print("LINES", " | ".join(api.text_lines(h)[:30])[:700])
b = base64.b64encode(gzip.compress(h.encode("utf8"), 9)).decode()
print("FIX", len(h), len(b))
for i in range(0, len(b), 700):
    print("B64", b[i:i + 700])
