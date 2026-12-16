"""Локальная копия для просмотра карты с автономными настройками и без запросов."""
import re
import sys
from pathlib import Path

source = Path(__file__).resolve().parents[4] / 'index.html'
dst = Path(sys.argv[1]).resolve()
if dst == source or dst.suffix != '.html':
    raise SystemExit('Выберите отдельный HTML для просмотра')
page = re.sub(r'<link [^>]*href="https://fonts\.googleapis\.com/[^>]+>', '', source.read_text())
prefix = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="connect-src 'none';img-src data: blob:;media-src data: blob:;font-src data:;frame-src 'none'">
<script>
(()=>{
 const data=new Map([['zv-ui','pro'],['zv-theme','light'],['zv-lang','ru'],['zv-onb','1']]);
 const storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v)),
   removeItem:k=>data.delete(k),clear:()=>data.clear(),key:i=>Array.from(data.keys())[i]??null,get length(){return data.size}};
 Object.defineProperty(window,'localStorage',{value:storage});
 window.fetch=async()=>new Response('{}',{status:404,headers:{'Content-Type':'application/json'}});
 if(location.hash!=='#match-dynamics')location.hash='match-dynamics';
})();
</script></head><body>"""
suffix = """<script>
window.addEventListener('load',()=>{
 const entry=document.querySelector('#v-dynamics').shadowRoot?.querySelector('[data-a="heat"]');
 if(entry)entry.click()
},{once:true});
</script></body></html>"""
dst.parent.mkdir(parents=True, exist_ok=True)
dst.write_text(prefix + page + suffix)
print(dst)
