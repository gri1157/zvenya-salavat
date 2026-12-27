'use strict';
// Изолированный обработчик в том же задании, только при наличии нового повтора.
// На сервер, в кэш лиги и журнал попадают только числовые наблюдения.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {execFile,spawn}=require('node:child_process');
const run=require('node:util').promisify(execFile);
const {createHash}=require('node:crypto');
const url='https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx';
const digest='427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7';

async function prepare(dir){
  const model=path.join(dir,'tiny.onnx'),lib=path.join(dir,'lib');
  const opts={timeout:55000,cwd:dir};
  await run('curl',['-fsSL','--proto','=https','--proto-redir','=https','--max-filesize','24000000','--max-time','35','-o',model,url],opts);
  if(createHash('sha256').update(fs.readFileSync(model)).digest('hex')!==digest)throw Error('weights');
  await run('python3',['-I','-m','pip','--isolated','install','--no-cache-dir','--disable-pip-version-check',
    '--no-deps','--require-hashes','--only-binary=:all:','--retries','1','--target',lib,
    '-r',path.join(__dirname,'motion-requirements.txt')],opts);
  return {model,lib};
}

// One unsigned millisecond timestamp, a count, then id (0 = puck), x, y.
// The shirt numbers live in a separate table and are never used as track IDs.
function pack({people,frames},row,at){
  if(!frames||frames.length<15||frames.length>640||people.length>80)return;
  if(at&&(frames[0][0]>=at*1000||frames.at(-1)[0]<at*1000-120))return;
  const bytes=[],sides=new Set();
  const put=n=>{if(!Number.isInteger(n)||n<0||n>65535)throw Error('coordinate');bytes.push(n&255,n>>8)};
  let prev=-1,dots=0,seen=0,near=false;
  for(const [side,n] of people){
    if(![0,1].includes(side)||!Number.isInteger(n)||n<0||n>99||n&&!Object.hasOwn(row.onIce[side],n))return;
  }
  for(const [ms,points] of frames){
    if(ms<=prev||ms>18000||points.length>13)return;
    prev=ms;put(ms);bytes.push(points.length);
    const keys=new Set(),shirts=new Set(),teams=[0,0];
    for(const [key,x,y] of points){
      if(!Number.isInteger(key)||key<0||key>people.length||keys.has(key)||x>=832||y>=468)return;
      keys.add(key);
      if(key){
        const [side,n]=people[key-1],id=side+':'+n;
        if(++teams[side]>6||n&&shirts.has(id))return;
        shirts.add(id);sides.add(side);
      }else dots++;
      bytes.push(key);put(x);put(y);
    }
    if(teams.every(Boolean)){
      seen++;
      if(!at||Math.abs(ms-at*1000)<1500)near=true;
    }
  }
  if(!near||sides.size!==2||seen<12||bytes.length>32000)return;
  return {v:1,people,count:frames.length,dots,data:Buffer.from(bytes).toString('base64')};
}

// После смены ракурса за воротами ещё может быть виден один вратарь.
// Уточняем только ориентир по склейке, без поправки хода самих кадров.
function align({people,frames},row,cue){
  let {at}=cue;
  if(cue.basis==='cut'){
    const last=frames.findLast(([,pts])=>
      new Set(pts.filter(([id])=>id).map(([id])=>people[id-1][0])).size===2)?.[0];
    if(last>=4600&&last<at*1000-1500&&
       !frames.some(([ms,pts])=>ms>last+600&&pts.some(([id])=>id))){
      at=(last-600)/1000;
      frames=frames.filter(([ms])=>ms<=last+200);
    }
  }
  const motion=pack({people,frames},row,at);
  if(motion)return {motion,at};
}

async function analyse({model,lib,python='python3'},frames,row,home,cue){
  const {at}=cue;
  const proc=spawn(python,['-I','-B',path.join(__dirname,'replay_tracker.py'),lib,model],{
    env:{PATH:process.env.PATH,OPENBLAS_NUM_THREADS:'1',OMP_NUM_THREADS:'1'},
    timeout:65000,stdio:['pipe','pipe','ignore']});
  const lines=[];
  const done=new Promise(resolve=>{
    proc.once('error',()=>resolve(false));
    proc.once('close',code=>resolve(code===0));
    proc.stdout.on('data',p=>lines.push(p));
  });
  proc.stdin.on('error',()=>{});
  proc.stdin.write(JSON.stringify({home,mine:row.mine,roster:row.onIce.map(t=>Object.keys(t).map(Number)),goalies:row.goalies,at})+'\n');
  try{
    for await(const batch of frames){
      if(proc.stdin.destroyed)break;
      // Блок пишем один раз. Дожидаемся чтения, чтобы не копить невостребованные кадры.
      await new Promise(resolve=>proc.stdin.write(batch.map(([ms,jpg])=>ms+' '+jpg+'\n').join(''),resolve));
    }
    proc.stdin.end();
    if(await done)return align(JSON.parse(Buffer.concat(lines)),row,cue);
  }finally{if(proc.exitCode===null)proc.kill()}
}

function pipeline(){
  let dir,ready;
  return {
    async get(){
      if(!ready){
        dir=fs.mkdtempSync(path.join(os.tmpdir(),'khl-vision-'));
        ready=prepare(dir).catch(()=>{console.log('::warning::Обработка кадров КХЛ недоступна. Повтор со штатным сбором.');return null});
      }
      return ready;
    },
    close(){if(dir)fs.rmSync(dir,{recursive:true,force:true})}
  };
}
module.exports={prepare,analyse,pipeline,pack,align};
