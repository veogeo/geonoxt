import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const base='https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app';
for(const path of ['/catalogue/#/dataset/54','/','/documents#/']) {
 const dir=await mkdtemp(join(tmpdir(),'noxt-direct-'));
 const chrome=spawn('google-chrome',['--headless=new','--no-sandbox','--disable-dev-shm-usage','--remote-debugging-port=9222','--window-size=1440,1000','--user-data-dir='+dir,'about:blank'],{stdio:'ignore'});
 let ws;
 try {
  let tab;
  for(let i=0;i<60;i++){try{tab=await (await fetch('http://127.0.0.1:9222/json/new?about:blank',{method:'PUT'})).json();break;}catch{await sleep(500);}}
  if(!tab)throw Error('Chrome unavailable');
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let id=0;const pending=new Map(), inflight=new Map(), errors=[], responses=[];
  const safe=u=>{try{const p=new URL(u);return p.origin===base?p.pathname:p.hostname+p.pathname;}catch{return 'unknown';}};
  ws.onmessage=ev=>{
   const m=JSON.parse(ev.data);
   if(m.id&&pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
   const p=m.params;
   if(m.method==='Network.requestWillBeSent')inflight.set(p.requestId,{path:safe(p.request.url),type:p.type,start:Date.now()});
   if(m.method==='Network.responseReceived'&&p.response.status>=400)responses.push([p.response.status,safe(p.response.url)]);
   if(m.method==='Network.loadingFinished'||m.method==='Network.loadingFailed'){
    const q=inflight.get(p.requestId);
    if(m.method==='Network.loadingFailed'&&q)errors.push(['network',q.path,p.errorText]);
    inflight.delete(p.requestId);
   }
   if(m.method==='Runtime.exceptionThrown')errors.push(['exception',p.exceptionDetails.exception?.className||p.exceptionDetails.text]);
   if(m.method==='Runtime.consoleAPICalled'&&p.type==='error')errors.push(['console',p.args.map(x=>x.className||x.type).join(',')]);
  };
  const call=(method,params={})=>new Promise((r,j)=>{const n=++id;pending.set(n,[r,j]);ws.send(JSON.stringify({id:n,method,params}));});
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Network.setCacheDisabled',{cacheDisabled:true});
  const snapshot=()=>evaluate(`(()=>({ready:document.readyState,viewer:!!document.querySelector('.page-dataset-viewer'),cards:document.querySelectorAll('.ms-resource-card').length,spinner:!!document.querySelector('.loading-spinner,.mapstore-loading'),text:document.body?.innerText.slice(0,100),scripts:document.scripts.length}))()`);
  const ready=s=>path.includes('dataset')?s?.viewer:s?.cards>0;
  await call('Page.navigate',{url:base+path});
  let state,start=Date.now();
  do{await sleep(1000);state=await snapshot();if(ready(state))break;}while(Date.now()-start<45000);
  console.log('DIRECT_COLD',path,Date.now()-start,JSON.stringify(state),'http',JSON.stringify(responses.slice(0,15)),'errors',JSON.stringify(errors.slice(0,15)),'pending',JSON.stringify([...inflight.values()].filter(q=>Date.now()-q.start>5000).slice(0,20).map(q=>[q.type,q.path,Math.round((Date.now()-q.start)/1000)])));
  if(!ready(state)){
   await call('Page.reload');start=Date.now();responses.length=0;errors.length=0;
   do{await sleep(1000);state=await snapshot();if(ready(state))break;}while(Date.now()-start<30000);
   console.log('DIRECT_RELOAD',path,Date.now()-start,JSON.stringify(state),'http',JSON.stringify(responses.slice(0,15)),'errors',JSON.stringify(errors.slice(0,15)));
  }
 }finally{ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
}
