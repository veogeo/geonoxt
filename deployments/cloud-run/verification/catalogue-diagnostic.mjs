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
  let id=0,opened=false,failed=false;const pending=new Map(), failures=[],apiRequests=new Map();
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.method==='Page.windowOpen') opened=true;
    if(m.method==='Network.requestWillBeSent' && m.params.request?.url?.includes('/api/v4/resources/')) {
      apiRequests.set(m.params.requestId,{url:m.params.request.url,status:null});
    }
    if(m.method==='Network.responseReceived' && apiRequests.has(m.params.requestId)) {
      apiRequests.get(m.params.requestId).status=m.params.response.status;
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
  // Exercise a direct resource URL with a fresh browser and no cached assets.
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
  console.log('CATALOGUE cold',JSON.stringify(cold),JSON.stringify(failures.slice(0,12)));
  if(!cold.cards) failed=true;
  failures.length=0;
  await call('Page.reload');await sleep(12000);
  console.log('CATALOGUE reload',JSON.stringify(await snapshot()),JSON.stringify(failures.slice(0,12)));
  failures.length=0;
  apiRequests.clear();
  const bbox='-97.0312,-71.9654,97.0312,71.9654';
  await call('Page.navigate',{url:base+'/catalogue/#/?f=store-raster&f=dataset&extent='+encodeURIComponent(bbox)});
  const filterStart=Date.now();let filteredRequest;
  do {
    const matchingRequests=Array.from(apiRequests.values()).filter(({url})=>{
      const parsed=new URL(url);
      return parsed.searchParams.has('extent') || parsed.searchParams.has('filter[bbox]') || parsed.searchParams.get('filter[subtypes]')==='raster';
    });
    filteredRequest=matchingRequests.find(({status})=>status===200)||matchingRequests.reverse().find(({status})=>status!==null);
    if(filteredRequest?.status===200 || (filteredRequest?.status!==null && filteredRequest?.status!==undefined && ![500,502,503,504].includes(filteredRequest.status))) break;
    await sleep(250);
  } while(Date.now()-filterStart<20000);
  const filteredState=await waitForCards();
  const filteredUrl=filteredRequest?.url?new URL(filteredRequest.url):null;
  const filterResult={
    status:filteredRequest?.status??null,
    bbox:filteredUrl?.searchParams.get('filter[bbox]')??null,
    legacyExtent:filteredUrl?.searchParams.has('extent')??false,
    pageLoadingError:await evaluate("document.body?.innerText.includes('Page Loading Error')??false"),
    visibleCards:filteredState.cards??0,
    elapsedMs:Date.now()-filterStart
  };
  console.log('CATALOGUE bbox filter',JSON.stringify(filterResult));
  if(filterResult.status!==200||filterResult.bbox!==bbox||filterResult.legacyExtent||filterResult.pageLoadingError||filterResult.visibleCards===0) failed=true;
  failures.length=0;
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:3,mobile:true});
  await call('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:5});
  await call('Page.navigate',{url:base+'/catalogue/#/'});const mobile=await waitForCards();
  console.log('CATALOGUE mobile ready',JSON.stringify(mobile));
  const point=await evaluate(`(()=>{const c=Array.from(document.querySelectorAll('.ms-resource-card')).find(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight;});if(!c)return null;const r=c.getBoundingClientRect();const a=c.querySelector('a[href]');return {x:Math.round(r.left+r.width/2),y:Math.round(Math.max(1,r.top)+Math.min(80,r.height/3,innerHeight-Math.max(1,r.top))),href:a?.getAttribute('href'),target:a?.target};})()`);
  console.log('CATALOGUE mobile target',JSON.stringify(point),'page',JSON.stringify(await snapshot()));
  if(point){
    opened=false;
    const before=await evaluate('location.pathname+location.hash');
    const tap=async()=>{await call('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:point.x,y:point.y}]});await call('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await sleep(3000);};
    await tap();const first=await evaluate('location.pathname+location.hash'),firstOpened=opened;
    console.log('CATALOGUE mobile navigation',JSON.stringify({before,first,after:await evaluate('location.pathname+location.hash')}));
    if(first===before && !firstOpened) failed=true;
  } else failed=true;
  console.log('CATALOGUE mobile errors',JSON.stringify(failures.slice(0,12)));
  if(failed && process.env.CHECK_CATALOGUE_STRICT==='1') throw Error('Cold homepage or first touch failed');
} finally {ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
