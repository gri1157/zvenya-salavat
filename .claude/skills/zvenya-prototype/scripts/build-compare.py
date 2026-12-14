from pathlib import Path
import base64, json, struct
root=Path(__file__).parent
assets={}
buttons={}
for version in ('before','after'):
    src=root/'shots'/version
    rows=buttons[version]=json.loads((src/'buttons.json').read_text())
    assert len(rows)==11
    assets[version]={}
    for key in rows:
        data=(src/(key+'.png')).read_bytes()
        assert struct.unpack('>II',data[16:24])==(780,1456)
        assets[version][key]='data:image/png;base64,'+base64.b64encode(data).decode()
assert buttons['before'].keys()==buttons['after'].keys()
template=(root/'compare-template.html').read_text()
out=template.replace('__ASSETS__',json.dumps(assets)).replace('__BUTTONS__',json.dumps(buttons))
(root/'compare.html').write_text(out)
