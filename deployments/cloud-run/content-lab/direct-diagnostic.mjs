import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const base='https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app';
for(const pattern of ['*api/v2/reqrules*','*api/v2/oidc/config*','*api/v2/datasets/54*']) {
 const dir=await mkdtemp(join(tmpdir(),'noxt-delay-'));
 const chrome=spawn('google-chrome',['--headless=new','--no-sandbox','--disable-dev-shm-usage','--remote-debugging-port=9222','--user-data-dir='+dir,'about:blank'],{stdio:'ignore'});
 let ws,closed=false;
 try {
  let tab;for(let i=0;i<60;i++){try{tab=await (await fetch('http://127.0.0.1:9222/json/new?about:blank',{method:'PUT'})).json();break;}catch{await sleep(500);}}
  if(!tab)throw Error('Chrome unavailable');
  ws=new WebSocket(tab.webSocketDebuggerUrl);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let id=0,intercepted=0;const pending=new Map();
  const call=(method,params={})=>new Promise((r,j)=>{const n=++id;pending.set(n,[r,j]);ws.send(JSON.stringify({id:n,method,params}));});
  ws.onmessage=ev=>{
   const m=JSON.parse(ev.data);
   if(m.id&&pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
   if(m.method==='Fetch.requestPaused'){
    intercepted++;const requestId=m.params.requestId;
    setTimeout(()=>{if(!closed)call('Fetch.continueRequest',{requestId}).catch(()=>{});},25000);
   }
  };
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
  await call('Fetch.enable',{patterns:[{urlPattern:pattern,requestStage:'Request'}]});
  await call('Page.navigate',{url:base+'/catalogue/#/dataset/54'});
  const snapshot=async()=>(await call('Runtime.evaluate',{expression:"!!document.querySelector('.page-dataset-viewer .ol-viewport, .page-dataset-viewer canvas')",returnByValue:true})).result?.value;
  await sleep(10000);const at10=await snapshot();
  await sleep(25000);const at35=await snapshot();
  console.log('DELAY_PROBE',pattern,JSON.stringify({intercepted,at10,at35}));
 }finally{closed=true;ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
}
