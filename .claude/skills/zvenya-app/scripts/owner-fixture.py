"""Изолированное окружение test-owner.cjs. Реальные api.H и /admin, вымышленные матчи и аккаунты."""
import hmac
import json
import os
import secrets
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

REPO = Path(__file__).resolve().parents[4]
OWNER, PRO = 900, 901
TOKEN = secrets.token_hex(24)
HOST = "owner.test"


def signed(uid):
    fields = {"query_id": "local-only", "auth_date": str(int(time.time())),
              "user": json.dumps({"id": uid, "first_name": f"QA_PRIVATE_{uid}"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    return urlencode(dict(fields, hash=hmac.digest(secret, check.encode(), "sha256").hex()))


def no_network(event, args):
    if event == "socket.connect" and args[1][0] != "127.0.0.1":
        raise RuntimeError("Внешние соединения запрещены")
    if event == "socket.getaddrinfo" and args[0] != "127.0.0.1":
        raise RuntimeError("Внешний DNS запрещён")


def seed(api, healthy):
    now = int(time.time())
    today = datetime.fromtimestamp(now, api.UFA).date()
    day = today.isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    api.BOT_SETUP.update(webhook=True, commands=True, menu=True, checked=now - 100)
    for i in range(14):
        uid = str(OWNER + i)
        api.load("names")[uid] = f"QA_PRIVATE_{uid}"
        api.load("subs")[uid] = dict(on=i < 11, goals=i < 9, ts=now - 900)
        if i < 7:
            picks = {day: {"gf": 2, "ga": 1, "w": "S"}}
            if i < 4:
                picks[yesterday] = {"gf": 3, "ga": 2, "w": "S"}
            api.load("game")[uid] = {"picks": picks}
    api.load("groups")["-10"] = dict(on=True, title="QA_PRIVATE_GROUP")
    api.load("leagues")["qa"] = dict(name="QA_PRIVATE_LEAGUE", owner=str(OWNER), members=[str(OWNER)])
    api.load("monitor").update(counts={yesterday: 9}, last_alert=now - 360,
                               issues=["Есть сообщения без подтверждения Telegram · /delivery"])
    for key in ["names", "subs", "groups", "game", "leagues", "monitor"]:
        api.save(key)
    api.pro_set(str(PRO), "yes")
    assert api.pro_state(str(PRO)) == "yes" and str(PRO) != api.configured_owner()
    if healthy:
        for count in [3, 5, 4, 8, 6, 9, 7]:
            api.record_delivery("QA_PRIVATE_TITLE", "sal", "goal",
                                {str(OWNER + j): "" for j in range(count)})
        assert api.daily_backup(now)
        api.load("monitor").update(day=day, backup=now, issues=[], last_alert=None)
        api.save("monitor")
    else:
        api.record_delivery("QA_PRIVATE_RECIPIENTS", "toros", "start", {"900": "", "901": ""})
        api.record_delivery("QA_PRIVATE_TITLE", "sal", "goal",
                            {"900": "", "901": "", "902": "403 Forbidden QA_PRIVATE_ERROR"})
    for key, opp, source in [("sal", "Ак Барс", "КХЛ"), ("toros", "Рубин", "ВХЛ")]:
        game = api.LIVE if key == "sal" else api.TL[key]
        game.update(on=True, d=day, o=opp, kickoff=now - 2600, home=True, period=2, us=2, them=1,
                    ts=now - 22, clock=1470, source=source, sync="agree",
                    sources=[dict(name=n, score="2:1", period=2) for n in (source, "Спорт-Экспресс")])
        room = api.chat_room(key, day)
        api.chat_store(room).update(n=1, msgs=[dict(id=1, uid="901", t=now - 9, a="Т",
                                                 nm="QA_PRIVATE_NAME", tx="QA_PRIVATE_CHAT")])
        api.chat_seen(room, "901", now)
    schedule = dict(api.calendar())
    schedule[day] = dict(o="Ак Барс", home=True, kickoff=now - 2600, deadline=now - 3200)
    api.calendar = lambda: schedule


def main():
    sys.dont_write_bytecode = True
    sys.addaudithook(no_network)
    with tempfile.TemporaryDirectory(prefix="owner-ui-") as data:
        os.environ.update(ZV_DATA=data, ZV_OWNER_ID=str(OWNER), BOT_TOKEN=TOKEN, ZV_HOST=HOST,
                          ZV_PAGE=str(REPO / "index.html"))
        sys.path.insert(0, str(REPO / ".github/server"))
        import api
        api.APP, api.HOST = "https://" + HOST, HOST
        sent = []

        def fake_tg(method, **params):
            sent.append((method, params.get("chat_id")))
            return {"ok": True, "result": {"message_id": len(sent)}}

        api.tg = fake_tg
        healthy = "--healthy" in sys.argv
        seed(api, healthy)
        answer = api.bot_update({"message": {"text": "/admin", "chat": {"type": "private", "id": OWNER},
                                             "from": {"id": OWNER, "first_name": "QA_PRIVATE_900"}}})
        assert answer["method"] == "sendMessage" and answer["chat_id"] == OWNER
        url = answer["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
        assert url.startswith(api.APP + "/api/owner?open=")
        with ThreadingHTTPServer(("127.0.0.1", 0), api.H) as server:
            threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
            try:
                print(json.dumps(dict(server=f"http://127.0.0.1:{server.server_port}", url=url,
                                      owner=signed(OWNER), pro=signed(PRO))), flush=True)
                done = sys.stdin.readline().strip()
            finally:
                server.shutdown()
        if done == "verify":
            assert sent == ([] if healthy else [("sendMessage", OWNER)]), sent
            backups = list(Path(data, "snapshots" if healthy else "manual").glob("*.zip"))
            assert len(backups) == 1
            with zipfile.ZipFile(backups[0]) as backup:
                assert backup.testzip() is None
                assert json.loads(backup.read("subs.json"))[str(PRO)]["on"]


if __name__ == "__main__":
    main()
