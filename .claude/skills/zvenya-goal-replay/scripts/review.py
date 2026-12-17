"""QA native uploads via actual HTTP app handler with in-memory Telegram."""
from pathlib import Path
import json, time, hmac, hashlib, urllib.parse, sys, subprocess, threading
root = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(root / ".github" / "server"))
from test_goal_media import GoalMedia, api, OWNER, GOAL, DAY, request, TOKEN  # noqa: E402

if len(sys.argv)!=4:
    raise SystemExit("review.py Goal.mp4 analysis.json output_directory")
out = Path(sys.argv[3]).resolve()
out.mkdir(parents=True,exist_ok=True)
t=GoalMedia()
t.setUp()
try:
    api._cal['games']={DAY:{"home":True,"o":"Северсталь"}}
    api.calendar.return_value=api._cal['games']
    t.video=Path(sys.argv[1]).read_bytes()
    t.json=Path(sys.argv[2]).read_bytes()
    match=dict(d=DAY,home=True,o="Северсталь",kickoff=int(time.time()-4500))
    when=2675
    astro=['Александр Жаровский','Александр Алексеев']
    goal={'t':when,'us':2,'them':1,'who':'Егор Сучков','a':astro,'mine':True}
    earlier=[dict(t=89,us=1,them=0,who='Ярослав Цулыгин',a=[],mine=True),dict(t=2410,us=1,them=1,who='Иван Подшивалов',mine=False,a=[])]
    api.LIVE.update(**match,goals=earlier+[goal],on=True,period=3,fin=False,x='',ts=int(time.time()),pens=[])
    api.load('subs')[str(OWNER)]={'on':True}
    txt=api.goal_text(match,'🚨 ГОЛ «САЛАВАТА»!',2,1,goal['who'],when,astro)
    api.push(txt,groups=False,kind='goal',goal=GOAL[1:])
    assert not request('/api/public/live')[2].count(b'replay')
    replay=t.upload(reply_to_message={'message_id':17},caption='')
    assert replay and t.messages[-2][0]=='editMessageMedia' and t.messages[-2][1]['media']['caption']==txt
    i=replay['id']
    # Независимая проверка Goal.mp4 — 1009 кадров с частотой 30 Гц.
    assert json.loads(request('/api/goal/'+i,user=OWNER)[2])=={'manual':True,'fps':30,'frame_count':1009}
    assert t.upload(112,doc=True,reply_to_message={'message_id':17},caption='')['analysis']
    api._cache.clear()
    assert json.loads(request('/api/goal/'+i,user=OWNER)[2])==json.loads(t.json)
    assert request('/api/public/goal/'+i+'.mp4')[2]==t.video
    assert request('/api/goal/'+i,user='33')[0]==403
    assert request('/api/goal/'+i)[0]==401
    assert request('/api/public/goal/'+i+'.mp4','bytes=700-707')[2]==t.video[700:708]
    assert json.loads(request('/api/goal/recent',user=OWNER)[2])['items'][0]['replay']['id']==i
    print('Real goal tested, label, mp4 bytes, seek, cache restart, 401, 403, archive, Pro JSON all passed.',len(t.video),flush=True)
    # Local test runner connects to the real server. No outgoing Telegram requests.
    user={'user':json.dumps({'id':OWNER,'first_name':'Тест'}),'auth_date':str(int(time.time()))}
    key=hmac.new(b'WebAppData',TOKEN.encode(),hashlib.sha256).digest()
    user['hash']=hmac.new(key,('\n'.join(f'{k}={v}' for k,v in sorted(user.items()))).encode(),hashlib.sha256).hexdigest()
    with api.ThreadingHTTPServer(('127.0.0.1',0),api.H) as server:
        config = dict(initData=urllib.parse.urlencode(user),id=OWNER,port=server.server_port)
        serving = threading.Thread(target=server.serve_forever,daemon=True)
        serving.start()
        try:
            subprocess.run(["node",str(Path(__file__).with_name("review.cjs").resolve()),str(out)],
                           input=json.dumps(config),text=True,check=True,cwd=str(root),timeout=150)
        finally:
            server.shutdown()
            serving.join()
finally:
    t.doCleanups()
