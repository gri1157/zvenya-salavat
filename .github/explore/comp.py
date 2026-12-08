import sys, re, json
sys.path.insert(0, ".github/server"); import api
def walk(o, path="", depth=0, out=None):
    if depth > 4: return
    if isinstance(o, dict):
        for k, v in list(o.items())[:12]:
            if isinstance(v, (dict, list)):
                print("  " * depth + f"{path}.{k}: {type(v).__name__} {len(v)}")
                walk(v, f"{path}.{k}", depth + 1)
            else:
                print("  " * depth + f"{path}.{k} = {str(v)[:80]}")
    elif isinstance(o, list) and o:
        walk(o[0], path + "[0]", depth + 1)
for mid, label in (("132580", "Торос 07.12 (гости)"), ("131626", "Толпар 06.12"), ("129446", "Салават 06.12")):
    page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    comp = api.se_obj(page, '"composition":') or {}
    pr = comp.get("personsByRole")
    print("==", label, type(pr).__name__, len(pr or []))
    walk(pr, "pbr")
    # все фамилии в составе
    names = re.findall(r'"lastName":"([^"]+)"', json.dumps(pr, ensure_ascii=False))
    print("  lastNames", len(names), names[:60])
