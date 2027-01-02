// Run on a GitHub hosted runner with its preinstalled Chrome and Node.
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
const dir = await mkdtemp(join(tmpdir(), 'noxt-chrome-'));
const chrome = spawn('google-chrome', ['--headless=new','--no-sandbox','--disable-dev-shm-usage',
  '--window-size=1440,1000','--remote-debugging-port=9222', '--user-data-dir='+dir, 'about:blank'], {stdio:'ignore'});
const sleep = ms => new Promise(r=>setTimeout(r,ms));
let ws;
try {
  let tab;
  for(let i=0;i<60;i++) {
    try { tab=await (await fetch('http://127.0.0.1:9222/json/new?about:blank',{method:'PUT'})).json(); break; }
    catch { await sleep(1000); }
  }
  if(!tab) throw Error('Chrome did not start');
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject;});
  let id=0; const pending=new Map(), network=new Map(), serviceUrls=new Map(), services=[], serviceAttempts=new Map(), wmsRequests=new Map(); let wmsImages=0;
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.method==='Network.requestWillBeSent') {
      let url=m.params.request.url.toLowerCase();
      try { url=decodeURIComponent(url); } catch {}
      if (/request=getmap/i.test(url)) wmsRequests.set(m.params.requestId,{status:'pending',started:Date.now()});
      const service=url.includes('getcapabilities') && url.includes('wfs')?'WFS':
        url.includes('describeprocess')?'WPS':null;
      if(service) {
        network.set(m.params.requestId,service);
        const parsed=new URL(m.params.request.url);
        serviceUrls.set(m.params.requestId,{path:parsed.pathname,version:parsed.searchParams.get('version')});
        serviceAttempts.set(m.params.requestId,{service,url:m.params.request.url,status:'pending',errorText:null,canceled:false,blockedReason:null});
      }
    }
    if(m.method==='Network.responseReceived' && wmsRequests.has(m.params.requestId)) {
      const item=wmsRequests.get(m.params.requestId); item.status=m.params.response.status; item.ms=Date.now()-item.started;
    }
    if(m.method==='Network.loadingFailed' && wmsRequests.has(m.params.requestId)) {
      const item=wmsRequests.get(m.params.requestId); item.status='failed'; item.ms=Date.now()-item.started;
    }
    if(m.method==='Network.responseReceived' && /request=getmap/i.test(m.params.response.url) &&
       /^image\//i.test(m.params.response.mimeType) && m.params.response.status===200) wmsImages++;
    if(m.method==='Network.responseReceived' && network.has(m.params.requestId)) {
      const attempt=serviceAttempts.get(m.params.requestId);
      if(attempt) attempt.status=m.params.response.status;
      services.push(network.get(m.params.requestId)+':'+m.params.response.status);
    }
    if(m.method==='Network.loadingFailed' && network.has(m.params.requestId)) {
      const attempt=serviceAttempts.get(m.params.requestId);
      if(attempt) {
        attempt.status='failed';
        attempt.errorText=m.params.errorText||null;
        attempt.canceled=Boolean(m.params.canceled);
        attempt.blockedReason=m.params.blockedReason||null;
      }
      services.push(network.get(m.params.requestId)+':failed');
    }
    if(m.id && pending.has(m.id)) {
      const [resolve,reject]=pending.get(m.id); pending.delete(m.id);
      m.error ? reject(Error(m.error.message)) : resolve(m.result);
    }
  };
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    const n=++id; pending.set(n,[resolve,reject]); ws.send(JSON.stringify({id:n,method,params}));
  });
  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable'); await call('Network.setCacheDisabled',{cacheDisabled:true});
  const base='https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app/catalogue/#/';
  const pages=[
    ['map/65',null,true],
    ['geostory/57','¿Cómo leer el territorio?',false,'Ubicar las zonas'],
    ['dashboard/58','6 zonas',true],
    ['geostory/60','Del mapa a la interpretación',false,'Compare las zonas'],
    ['dashboard/61','Escala ordinal',true]
  ];
  let failed=false;
  for(const [path,phrase,canvas,section] of pages) {
    await call('Page.navigate',{url:'about:blank'});
    await sleep(300);
    wmsImages=0; wmsRequests.clear();
    await call('Page.navigate',{url:base+path});
    let result={};
    for(let i=0;i<60;i++) {
      await sleep(2000);
      const ev=await call('Runtime.evaluate',{expression:
        '({text:document.body?.innerText||"",canvas:document.querySelectorAll("canvas,.ol-viewport").length})',
        returnByValue:true});
      result=ev.result?.value||{};
      if((!phrase || result.text?.includes(phrase)) && (!canvas || result.canvas>0)) break;
    }
    let ok=(!phrase || result.text?.includes(phrase)) && (!canvas || result.canvas>0);
    if(ok && section) {
      await call('Runtime.evaluate',{expression:
        'Array.from(document.querySelectorAll("h1,h2,h3,p")).find(e=>e.textContent.includes('+JSON.stringify(section)+'))?.scrollIntoView({block:"center"})'});
      let surfaces=0;
      for(let i=0;i<20;i++) {
        await sleep(1500);
        const ev=await call('Runtime.evaluate',{expression:'document.querySelectorAll("canvas,.ol-viewport").length',returnByValue:true});
        surfaces=ev.result?.value||0;
        if(surfaces) break;
      }
      ok=surfaces>0;
      result.canvas=surfaces;
    }
    if(canvas || section) {
      for(let i=0;i<120 && !wmsImages;i++) await sleep(1000);
      ok=ok && wmsImages>0;
    }
    const wmsSummary=[...wmsRequests.values()].reduce((a,r)=>{const k=String(r.status);a[k]=(a[k]||0)+1;return a;},{});
    console.log('BROWSER',path,ok?'OK':'FAIL','map surfaces',result.canvas||0,'WMS images',wmsImages,'WMS requests',JSON.stringify(wmsSummary));
    failed ||= !ok;
  }
  await call('Page.navigate',{url:'https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app/maps#/'});
  let listed=false;
  for(let i=0;i<45 && !listed;i++) {
    await sleep(2000);
    const ev=await call('Runtime.evaluate',{expression:'document.body?.innerText.includes("Laboratorio CDMX | Escenario de resiliencia")',returnByValue:true});
    listed=!!ev.result?.value;
  }
  console.log('BROWSER map catalogue listing',listed?'OK':'FAIL');
  failed ||= !listed;
  network.clear(); services.length=0; serviceAttempts.clear();
  await call('Page.navigate',{url:base+'dataset/54'});
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
  await call('Page.navigate',{url:base+'document/62'});
  let pdfReady=false;
  for(let i=0;i<60 && !pdfReady;i++) {
    await sleep(2000);
    pdfReady=await evaluate(`(()=>{
      const viewer=document.querySelector('.gn-pdf-viewer');
      const canvas=viewer?.querySelector('canvas.react-pdf__Page__canvas');
      if(!canvas || !viewer.querySelector('nav[aria-label="PDF pages"]')) return false;
      try {
        const data=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
        for(let p=0;p<data.length;p+=4) if(data[p+3]>0 && (data[p]<240 || data[p+1]<240 || data[p+2]<240)) return true;
      } catch {}
      return false;
    })()`);
  }
  console.log('BROWSER document/62 PDF canvas',pdfReady?'OK':'FAIL');
  failed ||= !pdfReady;
  await call('Page.navigate',{url:base+'dataset/54'});
  const clickText=async label=>evaluate(
    '(()=>{const e=Array.from(document.querySelectorAll("button,a,[role=button]")).find(e=>e.offsetParent && e.textContent.trim().toLowerCase()==='+JSON.stringify(label.toLowerCase())+'); if(e){e.click();return true}return false})()');
  let download=false;
  for(let i=0;i<60 && !download;i++) { await sleep(2000); download=await clickText('Download'); }
  let dialog=false;
  if(download) for(let i=0;i<15 && !dialog;i++) { await sleep(1000); dialog=await clickText('Export Data'); }
  let format=false;
  if(dialog) for(let i=0;i<30 && !format;i++) {
    await sleep(2000);
    format=await evaluate('document.body.innerText.includes("File Format")');
  }
  console.log('BROWSER dataset/54 export dialog',format?'OK':'FAIL');
  failed ||= !format;
  const attempts=Array.from(serviceAttempts.values());
  const serviceParam=(url,name)=>{
    for(const [key,value] of url.searchParams) if(key.toLowerCase()===name) return value;
    return null;
  };
  const summarizedAttempts=attempts.map((attempt,index)=>{
    const url=new URL(attempt.url);
    const requestName=serviceParam(url,'request');
    const identifier=serviceParam(url,'identifier');
    const laterSuccess=attempts.some((candidate,candidateIndex)=>{
      if(candidateIndex<=index||candidate.service!==attempt.service||Number(candidate.status)<200||Number(candidate.status)>=300) return false;
      const candidateUrl=new URL(candidate.url);
      return candidateUrl.pathname===url.pathname&&serviceParam(candidateUrl,'request')===requestName&&
        serviceParam(candidateUrl,'identifier')===identifier;
    });
    return {service:attempt.service,path:url.pathname,request:requestName,identifier:identifier||null,
      status:attempt.status,errorText:attempt.errorText,canceled:attempt.canceled,blockedReason:attempt.blockedReason,recoveredByLaterSuccess:laterSuccess};
  });
  console.log('BROWSER service responses',services.join(','));
  console.log('BROWSER service attempts',JSON.stringify(summarizedAttempts));
  if(format) {
    let options=[];
    const info=await evaluate(`(()=>{const label=Array.from(document.querySelectorAll('label')).find(e=>e.textContent.includes('File Format'));const control=label?.nextElementSibling?.querySelector('.Select-control,[role=combobox]');if(!control)return null;control.scrollIntoView({block:'center'});const r=control.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
    if(!info) throw Error('Format control not found');
    await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:info.x,y:info.y});
    await call('Input.dispatchMouseEvent',{type:'mousePressed',x:info.x,y:info.y,button:'left',clickCount:1});
    await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:info.x,y:info.y,button:'left',clickCount:1});
    for(let i=0;i<30;i++) {
      await sleep(1000);
      options=await evaluate('Array.from(document.querySelectorAll(".Select-option,.react-select__option,[role=option]")).map(e=>e.textContent.trim()).filter(Boolean)')||[];
      if(options.includes('GeoParquet')) break;
    }
    console.log('BROWSER export formats',options.join(', '));
    console.log('BROWSER format control',JSON.stringify(info));
    for(const [requestId,service] of network) {
      try {
        const {body}=await call('Network.getResponseBody',{requestId});
        const structure=service==='WFS' ? await evaluate(`(()=>{
          const doc=new DOMParser().parseFromString(${JSON.stringify(body)},'text/xml');
          const operations=Array.from(doc.getElementsByTagNameNS('*','Operation'));
          const feature=operations.find(x=>x.getAttribute('name')==='GetFeature');
          const parameters=feature?Array.from(feature.children).filter(x=>x.localName==='Parameter'):[];
          const format=parameters.find(x=>x.getAttribute('name')==='outputFormat');
          return {root:doc.documentElement.localName,operations:operations.map(x=>x.getAttribute('name')),
            parameters:parameters.map(x=>x.getAttribute('name')),
            values:format?Array.from(format.getElementsByTagNameNS('*','Value')).map(x=>x.textContent):[]};
        })()`) : null;
        console.log('BROWSER service body',service,JSON.stringify(serviceUrls.get(requestId)),JSON.stringify(structure));
      } catch {}
    }
    const required=['GeoParquet','Arrow IPC','FlatGeobuf','GeoPackage','JSON-FG','KMZ','Excel XLS','Excel XLSX'];
    const missing=required.filter(x=>!options.includes(x));
    const wpsAttempts=summarizedAttempts.filter(attempt=>attempt.service==='WPS');
    const unresolvedWpsFailures=wpsAttempts.filter(attempt=>(attempt.status==='failed'||Number(attempt.status)>=400)&&!attempt.recoveredByLaterSuccess);
    if(process.env.EXPECT_ADVANCED_FORMATS==='1'&&(!wpsAttempts.some(attempt=>Number(attempt.status)>=200&&Number(attempt.status)<300)||unresolvedWpsFailures.length)) {
      console.log('BROWSER WPS acceptance failure',JSON.stringify({successfulResponses:wpsAttempts.filter(attempt=>Number(attempt.status)>=200&&Number(attempt.status)<300).length,
        unresolvedFailures:unresolvedWpsFailures}));
      failed=true;
    }
    if(missing.length) {
      console.log('BROWSER missing formats',missing.join(', '));
      if(process.env.EXPECT_ADVANCED_FORMATS==='1') failed=true;
    }
  }
  if(failed && process.env.DIAGNOSTIC_ONLY!=='1') process.exitCode=1;
} finally {
  ws?.close(); chrome.kill(); await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});
}
