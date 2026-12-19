// Run on a GitHub hosted runner with its preinstalled Chrome and Node.
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
const dir = await mkdtemp(join(tmpdir(), 'noxt-chrome-'));
const chrome = spawn('google-chrome', ['--headless=new','--no-sandbox','--disable-dev-shm-usage',
  '--remote-debugging-port=9222', '--user-data-dir='+dir, 'about:blank'], {stdio:'ignore'});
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
  let id=0; const pending=new Map(), network=new Map(), services=[], scripts=[];
  let windowCatchBreakpoint;
  ws.onmessage=async ev=>{
    const m=JSON.parse(ev.data);
    if(m.method==='Runtime.exceptionThrown') console.log('BROWSER exception',m.params.exceptionDetails.text,m.params.exceptionDetails.exception?.description?.slice(0,500));
    if(m.method==='Runtime.consoleAPICalled' && m.params.type==='error') console.log('BROWSER console error',m.params.args.map(x=>String(x.value||x.description||'').slice(0,400)).join(' '));
    if(m.method==='Debugger.scriptParsed' && m.params.url.includes('/plugins/layer-download.')) {
      try {
        const {scriptSource}=await call('Debugger.getScriptSource',{scriptId:m.params.scriptId});
        const pos=scriptSource.indexOf('return We()(Dt).reduce');
        if(pos>=0) {
          const lines=scriptSource.slice(0,pos).split('\n');
          await call('Debugger.setBreakpoint',{location:{scriptId:m.params.scriptId,lineNumber:lines.length-1,columnNumber:lines.at(-1).length}});
          const catchPos=scriptSource.indexOf('.catch(function(e){return Me().Observable.of((0,s.Ur)([])',pos);
          if(catchPos>=0) {
            const lines2=scriptSource.slice(0,catchPos+1).split('\n');
            const bp=await call('Debugger.setBreakpoint',{location:{scriptId:m.params.scriptId,lineNumber:lines2.length-1,columnNumber:lines2.at(-1).length}});
            windowCatchBreakpoint=bp.breakpointId;
          }
          console.log('BROWSER parser breakpoint set');
        }
      } catch(e) { console.log('BROWSER breakpoint error',String(e)); }
    }
    if(m.method==='Debugger.paused') {
      try {
        const result=await call('Debugger.evaluateOnCallFrame',{callFrameId:m.params.callFrames[0].callFrameId,
          expression:m.params.hitBreakpoints?.includes(windowCatchBreakpoint)?'String(e?.stack||e)':'JSON.stringify({pairs:We()(Dt).slice(0,4),count:We()(Dt).length,advertised:a})',returnByValue:true});
        console.log('BROWSER parser state',String(result.result?.value||result.exceptionDetails?.text||'').slice(0,2500));
      } catch {} finally { await call('Debugger.resume'); }
    }
    if(m.method==='Debugger.scriptParsed' && m.params.url.includes('/static/mapstore/')) scripts.push([m.params.scriptId,m.params.url]);
    if(m.method==='Network.requestWillBeSent') {
      let url=m.params.request.url.toLowerCase();
      try { url=decodeURIComponent(url); } catch {}
      const service=url.includes('getcapabilities') && url.includes('wfs')?'WFS':
        url.includes('describeprocess')?'WPS':null;
      if(service) network.set(m.params.requestId,service);
    }
    if(m.method==='Network.responseReceived' && network.has(m.params.requestId))
      services.push(network.get(m.params.requestId)+':'+m.params.response.status);
    if(m.method==='Network.loadingFailed' && network.has(m.params.requestId))
      services.push(network.get(m.params.requestId)+':failed');
    if(m.id && pending.has(m.id)) {
      const [resolve,reject]=pending.get(m.id); pending.delete(m.id);
      m.error ? reject(Error(m.error.message)) : resolve(m.result);
    }
  };
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    const n=++id; pending.set(n,[resolve,reject]); ws.send(JSON.stringify({id:n,method,params}));
  });
  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable'); await call('Debugger.enable');
  const base='https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app/catalogue/#/';
  const pages=[
    ['map/56',null,true],
    ['geostory/57','Seis zonas de análisis',false,'El territorio'],
    ['dashboard/58','Resiliencia urbana',true],
    ['geostory/60','Una escala de tres niveles',false,'Compare las zonas'],
    ['dashboard/61','Guía de niveles',true]
  ];
  let failed=false;
  for(const [path,phrase,canvas,section] of pages) {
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
    console.log('BROWSER',path,ok?'OK':'FAIL','map surfaces',result.canvas||0);
    failed ||= !ok;
  }
  network.clear(); services.length=0;
  await call('Page.navigate',{url:base+'dataset/54'});
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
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
  if(format) {
    let options=[];
    const info=await evaluate(`(()=>{const label=Array.from(document.querySelectorAll('label')).find(e=>e.textContent.includes('File Format')); const root=label?.nextElementSibling; const selector='.Select-control,.react-select__control,[role=combobox],select'; const control=root?.matches(selector)?root:root?.querySelector(selector); if(control) control.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,button:0})); return {label:!!label,root:root?.className,control:control?.className};})()`);
    for(let i=0;i<30;i++) {
      await sleep(1000);
      options=await evaluate('Array.from(document.querySelectorAll(".Select-option,.react-select__option,[role=option]")).map(e=>e.textContent.trim()).filter(Boolean)')||[];
      if(options.includes('GeoParquet')) break;
    }
    console.log('BROWSER export formats',options.join(', '));
    console.log('BROWSER service responses',services.join(','),'select',JSON.stringify(info));
    for(const [requestId,service] of network) {
      try {
        const {body}=await call('Network.getResponseBody',{requestId});
        console.log('BROWSER service body',service,
          ['WFS_Capabilities','OperationsMetadata','outputFormat','ExceptionReport','GeoParquet','geoparquet','text/html'].filter(x=>body.includes(x)).join(','));
      } catch {}
    }
    const required=['GeoParquet','Arrow IPC','FlatGeobuf','GeoPackage','Excel XLS','Excel XLSX'];
    const missing=required.filter(x=>!options.includes(x));
    if(missing.length) {
      console.log('BROWSER missing formats',missing.join(', '));
      if(process.env.EXPECT_ADVANCED_FORMATS==='1') failed=true;
    }
  }
  for(const [scriptId,url] of scripts) {
    try {
      const {scriptSource}=await call('Debugger.getScriptSource',{scriptId});
      const matches=['GeoParquet','Arrow IPC','WFS_Capabilities.OperationsMetadata.Operation','application/vnd.apache.parquet','application/geopackage+sqlite3'].filter(x=>scriptSource.includes(x));
      if(matches.length) {
        const pos=scriptSource.indexOf('WFS_Capabilities.OperationsMetadata.Operation');
        console.log('BROWSER bundle',new URL(url).pathname,matches.join(','),pos>=0?scriptSource.slice(Math.max(0,pos-180),pos+4200):'');
      }
    } catch {}
  }
  if(failed) process.exitCode=1;
} finally {
  ws?.close(); chrome.kill(); await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});
}
