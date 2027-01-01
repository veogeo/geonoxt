import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const dir=await mkdtemp(join(tmpdir(),'noxt-catalogue-'));
const chrome=spawn('google-chrome',['--headless=new','--no-sandbox','--disable-dev-shm-usage',
  '--remote-debugging-port=9222','--window-size=1440,1000','--user-data-dir='+dir,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let ws;
try {
  let tab;
  for(let i=0;i<60;i++){try{tab=await (await fetch('http://127.0.0.1:9222/json/new?about:blank',{method:'PUT'})).json();break;}catch{await sleep(1000);}}
  if(!tab) throw Error('Chrome unavailable');
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let id=0,opened=false,failed=false;const pending=new Map(), failures=[],mobileTrace=[];
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.method==='Page.windowOpen') opened=true;
    if(m.method==='Runtime.bindingCalled' && m.params.name==='catalogueTapTrace') {
      try { mobileTrace.push(JSON.parse(m.params.payload)); } catch {}
    }
    if(m.id && pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
    if(m.method==='Runtime.exceptionThrown') failures.push('exception '+(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text).split('\n')[0].slice(0,300));
    if(m.method==='Runtime.consoleAPICalled' && m.params.type==='error') failures.push('console '+m.params.args.map(x=>String(x.value||x.description||'').slice(0,180)).join(' '));
    if(m.method==='Network.responseReceived' && m.params.response.status>=400) {
      try{failures.push('HTTP '+m.params.response.status+' '+new URL(m.params.response.url).pathname);}catch{}
    }
    if(m.method==='Network.loadingFailed') failures.push('network '+m.params.errorText);
  };
  const call=(method,params={})=>new Promise((r,j)=>{const n=++id;pending.set(n,[r,j]);ws.send(JSON.stringify({id:n,method,params}));});
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
  await call('Runtime.addBinding',{name:'catalogueTapTrace'});
  const traceSource=`(()=>{window.__catalogueTapTraceEnabled=false;const describe=node=>node instanceof Element?{tag:node.tagName.toLowerCase(),role:node.getAttribute('role'),className:typeof node.className==='string'?node.className.slice(0,140):''}:null;for(const type of ['pointerdown','pointerup','touchstart','touchend','click'])document.addEventListener(type,event=>{if(!window.__catalogueTapTraceEnabled)return;const target=event.target instanceof Element?event.target:event.target?.parentElement;const card=target?.closest('.ms-resource-card');if(!card)return;const control=target.closest('button,input,select,textarea,[role="button"],[role="menuitem"]');const touch=event.changedTouches?.[0]||event.touches?.[0]||event;catalogueTapTrace(JSON.stringify({type:event.type,isTrusted:event.isTrusted,pointerType:event.pointerType||null,detail:event.detail,clientX:Number.isFinite(touch.clientX)?touch.clientX:null,clientY:Number.isFinite(touch.clientY)?touch.clientY:null,target:describe(target),card:describe(card),matchedControl:describe(control),path:event.composedPath().slice(0,8).map(describe).filter(Boolean)}));},true)})()`;
  await call('Page.addScriptToEvaluateOnNewDocument',{source:traceSource});
  const base='https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app';
  const snapshot=()=>evaluate(`(()=>({url:location.pathname+location.hash,ready:document.readyState,
    home:document.querySelector('#gn-home-resources-grid')?.children.length??null,
    featured:document.querySelector('#gn-home-featured-resources-grid')?.children.length??null,
    cards:document.querySelectorAll('.ms-resource-card').length,
    container:document.querySelector('#ms-container')?.children.length??null,
    text:document.body?.innerText.slice(0,180)}))()`);
  const waitForCards=async()=>{
    const start=Date.now();
    let state;
    do {
      await sleep(1000);
      state=await snapshot();
      if(state?.cards) return {...state,elapsedMs:Date.now()-start};
    } while(Date.now()-start<60000);
    return {...state,elapsedMs:Date.now()-start};
  };
  // A direct dataset URL must render on the first visit without a reload.
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  await call('Page.navigate',{url:base+'/catalogue/#/dataset/54'});
  const directStart=Date.now();
  let direct=false;
  do {
    await sleep(1000);
    direct=await evaluate("!!document.querySelector('.page-dataset-viewer .ol-viewport, .page-dataset-viewer canvas')");
    if(direct) break;
  } while(Date.now()-directStart<60000);
  console.log('CATALOGUE direct',JSON.stringify({ready:direct,elapsedMs:Date.now()-directStart}),JSON.stringify(failures.slice(0,12)));
  if(!direct) failed=true;
  failures.length=0;
  await call('Page.navigate',{url:'about:blank'});
  await call('Network.clearBrowserCache');
  await call('Page.navigate',{url:base+'/#/'});
  const cold=await waitForCards();
  const timing=await evaluate(`(()=>{const n=performance.getEntriesByType('navigation')[0];return n?{
    responseStartMs:Math.round(n.responseStart),responseEndMs:Math.round(n.responseEnd),
    domInteractiveMs:Math.round(n.domInteractive),domContentLoadedMs:Math.round(n.domContentLoadedEventEnd),
    loadMs:Math.round(n.loadEventEnd),transferSize:n.transferSize,type:n.type}:null;})()`);
  console.log('CATALOGUE navigation timing',JSON.stringify(timing));
  console.log('CATALOGUE cold',JSON.stringify(cold),JSON.stringify(failures.slice(0,12)));
  if(!cold.cards) failed=true;
  failures.length=0;
  await call('Page.reload');await sleep(12000);
  console.log('CATALOGUE reload',JSON.stringify(await snapshot()),JSON.stringify(failures.slice(0,12)));
  failures.length=0;
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:3,mobile:true});
  await call('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:5});
  await call('Page.navigate',{url:base+'/catalogue/#/'});const mobile=await waitForCards();
  console.log('CATALOGUE mobile ready',JSON.stringify(mobile));
  const point=await evaluate(`(()=>{const c=Array.from(document.querySelectorAll('.ms-resource-card')).find(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight;});if(!c)return null;const a=c.querySelector('a._absolute[href]')||c.querySelector('a[href]');const r=(a||c).getBoundingClientRect();const top=Math.max(0,r.top);return {x:Math.max(0,Math.min(innerWidth-1,Math.round(r.left+r.width/2))),y:Math.max(0,Math.min(innerHeight-1,Math.round(top+Math.min(80,r.height/3,Math.max(0,innerHeight-1-top))))),href:a?.href,target:a?.target||'_self'};})()`);
  console.log('CATALOGUE mobile target',JSON.stringify(point),'page',JSON.stringify(await snapshot()));
  if(point){
    const hit=await evaluate(`(()=>{const e=document.elementFromPoint(${point?.x??0},${point?.y??0});const card=e?.closest('.ms-resource-card');const describe=node=>node?{tag:node.tagName?.toLowerCase(),role:node.getAttribute?.('role'),className:typeof node.className==='string'?node.className.slice(0,140):'',href:node.href||null}:null;return {target:describe(e),card:describe(card),control:describe(e?.closest('button,input,select,textarea,[role="button"],[role="menuitem"]'))};})()`);
    console.log('CATALOGUE mobile hit',JSON.stringify(hit));
    mobileTrace.length=0;
    await evaluate('window.__catalogueTapTraceEnabled=true');
    opened=false;
    const before=await evaluate('location.pathname+location.hash');
    const tap=async()=>{await call('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:point.x,y:point.y}]});await call('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await sleep(3000);};
    await tap();const first=await evaluate('location.pathname+location.hash'),firstOpened=opened;
    console.log('CATALOGUE mobile navigation',JSON.stringify({before,first,after:await evaluate('location.pathname+location.hash'),eventTrace:mobileTrace}));
    if(first===before && !firstOpened) failed=true;
  } else failed=true;
  console.log('CATALOGUE mobile errors',JSON.stringify(failures.slice(0,12)));
  if(failed && process.env.CHECK_CATALOGUE_STRICT==='1') throw Error('Cold homepage or first touch failed');
} finally {ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
