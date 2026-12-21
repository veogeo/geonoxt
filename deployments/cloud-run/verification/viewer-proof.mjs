import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const cogId=process.env.COG_ID;
const datasetId=process.env.DATASET_ID || '54';
if(!/^\d+$/.test(cogId||'') || !/^\d+$/.test(datasetId)) throw Error('Set numeric COG_ID and DATASET_ID');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const dir=await mkdtemp(join(tmpdir(),'noxt-proof-'));
const chrome=spawn('google-chrome',['--headless=new','--no-sandbox','--disable-dev-shm-usage',
  '--remote-debugging-port=9222','--user-data-dir='+dir,'about:blank'],{stdio:'ignore'});
let ws,closed=false;
try {
  let tab;
  for(let i=0;i<60;i++){try{tab=await (await fetch('http://127.0.0.1:9222/json/new?about:blank',{method:'PUT'})).json();break;}catch{await sleep(500);}}
  if(!tab) throw Error('Chrome unavailable');
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let id=0,intercepted=0,images=0;const pending=new Map(),errors=[];
  const call=(method,params={})=>new Promise((r,j)=>{const n=++id;pending.set(n,[r,j]);ws.send(JSON.stringify({id:n,method,params}));});
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.id&&pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
    if(m.method==='Fetch.requestPaused'){
      intercepted++;const requestId=m.params.requestId;
      setTimeout(()=>{if(!closed)call('Fetch.continueRequest',{requestId}).catch(()=>{});},25000);
    }
    if(m.method==='Network.responseReceived'){
      const r=m.params.response;
      if(r.status===200 && r.mimeType.toLowerCase().startsWith('image/') && /request=getmap/i.test(r.url))images++;
      if(r.status>=400)try{errors.push(r.status+' '+new URL(r.url).pathname);}catch{}
    }
  };
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
  const viewer=()=>evaluate("!!document.querySelector('.page-dataset-viewer .ol-viewport, .page-dataset-viewer canvas')");
  const base=(process.env.BASE_URL || 'https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app').replace(/\/$/,'');
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  await call('Fetch.enable',{patterns:[{urlPattern:'*api/v2/oidc/config*',requestStage:'Request'}]});
  await call('Page.navigate',{url:base+'/catalogue/#/dataset/'+datasetId});
  const start=Date.now();let ready=false;
  while(Date.now()-start<55000){await sleep(1000);ready=await viewer();if(ready)break;}
  console.log('OIDC_DELAY',JSON.stringify({ready,intercepted,elapsedMs:Date.now()-start,errors:errors.slice(0,8)}));
  if(!ready || intercepted!==1)throw Error('Delayed OIDC startup failed');
  await call('Fetch.disable');await call('Page.navigate',{url:'about:blank'});await sleep(500);
  images=0;errors.length=0;
  await call('Page.navigate',{url:base+'/catalogue/#/dataset/cog/'+cogId});
  const cogStart=Date.now();let cogReady=false;
  while(Date.now()-cogStart<90000){await sleep(1000);cogReady=await viewer();if(cogReady&&images)break;}
  console.log('COG_VIEWER',JSON.stringify({ready:cogReady,wmsImages:images,elapsedMs:Date.now()-cogStart,errors:errors.slice(0,8)}));
  if(!cogReady || !images)throw Error('COG viewer did not render a WMS image');
} finally {closed=true;ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
