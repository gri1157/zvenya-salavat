"""Автономный просмотр уведомления на данных архивной заявки. Сеть и реальные службы исключены."""
import argparse
import base64
import copy
import gzip
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[4]
server = root / ".github/server"
sys.path.insert(0, str(server))
day = "2026-12-06"


def sample():
    import api
    import lineup_match as lm
    import sostav
    fixture = server / "fixtures"
    image = (fixture / "sostav-2026-12-06.jpg").read_bytes()
    tg_page = gzip.open(fixture / "tg-hcsu61.html.gz", "rt", encoding="utf8").read()
    protocol = json.loads((fixture / "lineup-khl-2026-12-06.json").read_text(encoding="utf8"))
    ko = api.calendar()[day]["kickoff"]
    calls = []

    def capture(method, **params):
        assert params["chat_id"] in (101, 102)
        calls.append(dict(method=method, **params))
        return {"ok": True, "result": {"message_id": len(calls)}}

    def run(seconds, raw):
        return api.lineup_tick(ko-seconds, lambda url: tg_page if url == api.TG_CHANNEL else "",
                               lambda url: raw, {"khl": lambda *_: protocol})

    with patch.object(api, "tg", capture), patch("urllib.request.urlopen", side_effect=RuntimeError("offline")):
        api.load("subs").update({"101": {"on": True, "events_sal": ["lineup"]},
                                 "102": {"on": True, "events_sal": ["lineup"]},
                                 "103": {"on": True, "events_sal": ["goal"]},
                                 "104": {"on": False, "events_sal": ["lineup"]}})
        api.load("groups")["-42"] = {"on": True}
        assert run(3000, image)
        first = api.public_lineup(ko-2999)
        assert first["post"] == 43139 and set(first["sources"]) == {"hcsu61", "khl"}
        assert lm._names(first) == lm._names(protocol)
        assert not run(2800, image) and len(calls) == 2
        # Только здесь подменяем порядок двух форвардов. Это сценарий проверки, не факт матча.
        change = copy.deepcopy(first)
        change["f"][0][0], change["f"][1][0] = change["f"][1][0], change["f"][0][0]
        with patch.object(sostav, "read", return_value=change):
            assert run(2560, b"edited-photo")
            assert not run(2350, b"edited-photo")
        second = api.public_lineup(ko-2340)
        assert second["revision"] == 2 and len(second["changes"]) == 2
        for uid in (101, 102):
            entries = [c for c in calls if c["chat_id"] == uid]
            assert [c["method"] for c in entries] == ["sendMessage", "editMessageText", "sendMessage"]
        return {"entries": [first, second], "messages": [c["text"] for c in entries],
                "href": entries[0]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"].split("#")[-1]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    dst = parser.parse_args().file.resolve()
    if dst.suffix != ".html" or root in dst.parents:
        raise SystemExit("Укажите отдельный HTML вне репозитория")
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, ZV_OWNER_ID="101", BOT_TOKEN="test",
                                                        ZV_DATA=temp, ZV_PAGE=str(root / "index.html")):
        data = sample()
    page = re.sub(r'<link [^>]*href="https://fonts\.googleapis\.com/[^>]+>', '',
                  (root / "index.html").read_text(encoding="utf-8"))
    template = Path(__file__).with_name("preview.html").read_text(encoding="utf8")
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(template.replace("__PROOF__", payload).replace("__APP__", base64.b64encode(page.encode()).decode()),
                   encoding="utf8")
    print("Подтверждены 22 игрока, 2 получателя, 1 правка и 1 уточнение каждому.", dst)
