"""Личный просмотр двух голов «Северстали». Только локальная страница и плееры КХЛ."""
import argparse
import json
import re
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

here = Path(__file__).resolve().parent
root = here if (here / "index.html").exists() else here.parents[3]
sys.path.insert(0, str(root / ".github" / "server"))
from khl_replay import items

day = "2026-12-06"
source = root / "index.html"
archive = SimpleNamespace(PAGE=str(source), LIVE={})
match = next(g for g in json.loads((root / ".github/data/league-games.json").read_text(encoding="utf8"))["g"].values()
             if g["d"] == day and g["h"] == "Салават Юлаев")
goals, score = [], [0, 0]
for t, side, player, assists, *_ in match["gl"]:
    if t <= 2873:
        score[side] += 1
        goals.append(dict(t=t, us=score[0], them=score[1], mine=side == 0, who=player, a=assists))
content = re.sub(r'<link [^>]*href="https://fonts\.googleapis\.com/[^>]+>', '', source.read_text(encoding="utf8"))
prefix = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="connect-src 'self';img-src data: blob:;media-src 'none';font-src data:;frame-src https://api-video.khl.ru;script-src 'unsafe-inline'">
<script>
(()=>{
 const lite=location.pathname==='/lite';
 const data=new Map([['zv-ui',lite?'lite':'pro'],['zv-team','sal'],['zv-theme','light'],['zv-lang','ru'],['zv-onb','1']]);
 const storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v)),
   removeItem:k=>data.delete(k),clear:()=>data.clear(),key:i=>Array.from(data.keys())[i]??null,get length(){return data.size}};
 Object.defineProperty(window,'localStorage',{value:storage});
 location.hash=lite?'games':'match-dynamics';
})();
</script></head><body>"""
content = content.replace('"Live":"Матч идёт"', '"Replay":"Запись · 06.12.2026"')
suffix = """<style>
.livefeed .lv-dot,.livebar .lv-dot{display:none}
</style><script>
window.addEventListener('load',()=>{
 if(location.pathname==='/lite')return;
 const pro=document.querySelector('#v-dynamics').shadowRoot;
 const tap=a=>pro.querySelector('[data-a="'+a+'"]')?.click();
 tap('tab:matches');tap('match:2026-12-06');tap('heat:2026-12-06');tap('hs:1');tap('hm:2');
 pro.querySelector('.hm-log summary')?.click();
 const row=[...pro.querySelectorAll('.hm-row')].find(x=>x.textContent.includes('47:53'));
 row?.click();row?.blur();
 requestAnimationFrame(()=>pro.querySelector('.hm-info')?.scrollIntoView({block:'center'}));
},{once:true});
</script></body></html>"""
page = (prefix + content + suffix).encode("utf8")


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        body, mime, status = {}, "application/json", 200
        if path in ("/", "/lite"):
            body, mime = page, "text/html"
        elif path == "/api/public/live":
            now = int(time.time())
            body = dict(on=True, fin=False, d=day, home=True, o=match["a"], us=score[0], them=score[1],
                        kickoff=now-5100, ts=now, period=3, x="", goals=goals, pens=[])
        elif re.fullmatch(r"/api/public/khl-replays/\d{4}-\d\d-\d\d", path):
            body = dict(items=items(archive, path.rsplit("/", 1)[1]))
        elif path == "/api/public/chats":
            body = {"tabs": {}}
        elif not path.startswith("/api/"):
            status = 404
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Preview) as server:
        url = "http://127.0.0.1:%d/" % server.server_port
        print("Pro", url, "\nLite", url + "lite", "\nДля остановки нажмите Ctrl+C", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
