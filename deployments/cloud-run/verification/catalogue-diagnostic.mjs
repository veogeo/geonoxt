import {spawn} from 'node:child_process';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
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
  let id=0,failed=false,mainFrameId=null,forceRootDiscoveryFailure=false,rootDiscoveryRequests=0,forcedRootStatus=null,trackProfileRequests=false;const pending=new Map(), failures=[],apiRequests=new Map(),mobileNavigations=[],windowOpenEvents=[],rootProbeRequests=[],legacyProfileRequests=[];
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.method==='Fetch.requestPaused') {
      const requestId=m.params.requestId;
      const path=(()=>{try{return new URL(m.params.request.url).pathname;}catch{return '';}})();
      if(path==='/api/v4/') {
        rootDiscoveryRequests+=1;
        const rootRequest={networkId:m.params.networkId||null,status:null,finished:false,forced:false};
        rootProbeRequests.push(rootRequest);
        if(forceRootDiscoveryFailure) {
          forceRootDiscoveryFailure=false;
          forcedRootStatus=503;
          rootRequest.forced=true;
          void call('Fetch.fulfillRequest',{requestId,responseCode:503,responseHeaders:[{name:'content-type',value:'application/json'}],body:Buffer.from(JSON.stringify({detail:'synthetic cold-start response'})).toString('base64')}).catch(error=>failures.push('Fetch fulfill '+String(error?.message||error)));
        } else {
          void call('Fetch.continueRequest',{requestId}).catch(error=>failures.push('Fetch continue '+String(error?.message||error)));
        }
      } else {
        void call('Fetch.continueRequest',{requestId}).catch(error=>failures.push('Fetch continue '+String(error?.message||error)));
      }
    }
    if(m.method==='Page.windowOpen') windowOpenEvents.push({url:m.params.url||null,target:m.params.windowName||''});
    if(m.method==='Page.frameNavigated' && !m.params.frame.parentId) {
      mainFrameId=m.params.frame.id;
      mobileNavigations.push(m.params.frame.url);
    }
    if(m.method==='Page.navigatedWithinDocument' && (!mainFrameId || m.params.frameId===mainFrameId)) {
      mobileNavigations.push(m.params.url);
    }
    if(m.method==='Network.requestWillBeSent' && m.params.request?.url?.includes('/api/v4/resources/')) {
      apiRequests.set(m.params.requestId,{requestId:m.params.requestId,url:m.params.request.url,status:null,finished:false});
    }
    if(m.method==='Network.requestWillBeSent' && trackProfileRequests) {
      try {
        const requestUrl=new URL(m.params.request.url);
        if(/^\/api\/(?:v2\/)?(?:resources|base|group_profile|groups|groupcategory)\/?$/.test(requestUrl.pathname)) {
          legacyProfileRequests.push({path:requestUrl.pathname});
        }
      } catch {}
    }
    if(m.method==='Network.responseReceived' && apiRequests.has(m.params.requestId)) {
      apiRequests.get(m.params.requestId).status=m.params.response.status;
    }
    if(m.method==='Network.responseReceived') {
      const rootRequest=rootProbeRequests.find(request=>request.networkId===m.params.requestId);
      if(rootRequest) rootRequest.status=m.params.response.status;
    }
    if(m.method==='Network.loadingFinished' && apiRequests.has(m.params.requestId)) {
      apiRequests.get(m.params.requestId).finished=true;
    }
    if(m.method==='Network.loadingFinished') {
      const rootRequest=rootProbeRequests.find(request=>request.networkId===m.params.requestId);
      if(rootRequest) rootRequest.finished=true;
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
  await call('Fetch.enable',{patterns:[{urlPattern:'*://*/api/v4/*',requestStage:'Request'}]});
  rootDiscoveryRequests=0;forcedRootStatus=null;rootProbeRequests.length=0;forceRootDiscoveryFailure=true;
  await call('Page.navigate',{url:base+'/catalogue/#/'});
  const cold=await waitForCards();
  const bootstrapError=await evaluate("document.querySelector('[role=alert]')?.innerText??null");
  await call('Fetch.disable');
  const rootResponseSequence=rootProbeRequests.map(({status,finished,forced})=>({status,finished,forced}));
  const coldRecovery={...cold,forcedRootStatus,rootDiscoveryRequests,rootResponseSequence,bootstrapError};
  console.log('CATALOGUE cold retry',JSON.stringify(coldRecovery),JSON.stringify(failures.slice(0,12)));
  if(!cold.cards||forcedRootStatus!==503||rootDiscoveryRequests<2||!rootResponseSequence.some(request=>request.forced&&request.status===503&&request.finished)||!rootResponseSequence.some(request=>!request.forced&&request.status===200&&request.finished)||bootstrapError) failed=true;
  failures.length=0;
  await call('Page.reload');await sleep(12000);
  console.log('CATALOGUE reload',JSON.stringify(await snapshot()),JSON.stringify(failures.slice(0,12)));
  failures.length=0;
  apiRequests.clear();
  const profileStart=Date.now();
  await call('Page.navigate',{url:base+'/people/profile/admin/?limit=16&offset=0'});
  let profileState=await snapshot();
  let profileRequests=[];
  let profileView=null;
  do {
    await sleep(250);
    profileState=await snapshot();
    profileRequests=Array.from(apiRequests.values()).filter(({url})=>{
      try{return new URL(url).searchParams.get('filter[owner]')==='admin';}catch{return false;}
    });
    profileView=await evaluate(`(()=>{const text=document.body?.innerText||'';return {
      path:location.pathname,
      pageLabelNaN:/page\\s+\\d+\\s+of\\s+NaN/i.test(text),
      pageLoadingError:/Page Loading Error/i.test(text),
      heading:document.querySelector('h1')?.innerText||null
    };})()`);
    const redirectedToLogin=/^\/account\/login\/?$/i.test(profileView?.path||'');
    if(profileRequests.some(({status,finished})=>status===200&&finished)||redirectedToLogin) break;
  } while(Date.now()-profileStart<20000);
  const profileSuccess=profileRequests.find(({status,finished})=>status===200&&finished);
  const profileLast=profileRequests[profileRequests.length-1];
  const profileUrl=profileSuccess?.url?new URL(profileSuccess.url):profileLast?.url?new URL(profileLast.url):null;
  const profileResult={
    mode:profileView?.path&&/^\/account\/login\/?$/i.test(profileView.path)?'anonymous-login-gate':'authenticated',
    path:profileView?.path??null,
    status:profileSuccess?.status??profileLast?.status??null,
    owner:profileUrl?.searchParams.get('filter[owner]')??null,
    page:profileUrl?.searchParams.get('page[number]')??null,
    pageSize:profileUrl?.searchParams.get('page[size]')??null,
    sort:profileUrl?.searchParams.get('sort')??null,
    attempts:profileRequests.map(({status,finished})=>({status,finished})),
    visibleCards:profileState?.cards??0,
    pageLabelNaN:profileView?.pageLabelNaN??false,
    pageLoadingError:profileView?.pageLoadingError??false,
    elapsedMs:Date.now()-profileStart
  };
  console.log('CATALOGUE anonymous profile gate',JSON.stringify(profileResult),JSON.stringify(failures.slice(0,12)));
  if(profileResult.mode!=='anonymous-login-gate'||profileResult.pageLabelNaN||profileResult.pageLoadingError) failed=true;
  const credentialsFile=process.env.PROFILE_ACCEPTANCE_CREDENTIALS_FILE;
  let profileCredentials=null;
  if(credentialsFile) {
    try { profileCredentials=JSON.parse(await readFile(credentialsFile,'utf8')); }
    catch(error) { throw new Error('Could not read the temporary profile acceptance credentials: '+String(error?.message||error)); }
  }
  if(!profileCredentials?.username||!profileCredentials?.password) {
    console.log('CATALOGUE authenticated profile',JSON.stringify({available:false,reason:'temporary account credentials unavailable'}));
    if(process.env.CHECK_CATALOGUE_STRICT==='1') failed=true;
  } else {
    apiRequests.clear();legacyProfileRequests.length=0;trackProfileRequests=true;failures.length=0;
    const profileTarget=`/people/profile/${encodeURIComponent(profileCredentials.username)}/?limit=16&offset=0`;
    const loginUrl=new URL('/account/login/',base);loginUrl.searchParams.set('next',profileTarget);
    await call('Page.navigate',{url:loginUrl.toString()});
    let loginFormReady=false;
    for(let attempt=0;attempt<40;attempt++) {
      await sleep(500);
      loginFormReady=await evaluate("Boolean(document.querySelector('form[action*=login] input[type=password]'))");
      if(loginFormReady) break;
    }
    if(!loginFormReady) throw new Error('The deployed site did not expose the GeoNode login form for the synthetic profile session');
    const loginSubmitted=await evaluate(`(()=>{
      const form=document.querySelector('form[action*="login"]');
      const login=form?.querySelector('input[name="login"],input[name="username"],input[type="email"]');
      const password=form?.querySelector('input[name="password"],input[type="password"]');
      if(!form||!login||!password)return false;
      login.value=${JSON.stringify(profileCredentials.username)};
      password.value=${JSON.stringify(profileCredentials.password)};
      for(const input of [login,password]) {
        input.dispatchEvent(new Event('input',{bubbles:true}));
        input.dispatchEvent(new Event('change',{bubbles:true}));
      }
      form.requestSubmit();return true;
    })()`);
    if(!loginSubmitted) throw new Error('The deployed GeoNode login form could not submit the synthetic profile credentials');
    let authenticatedPath=null;
    for(let attempt=0;attempt<50;attempt++) {
      await sleep(500);
      authenticatedPath=await evaluate('location.pathname');
      if(authenticatedPath===`/people/profile/${encodeURIComponent(profileCredentials.username)}/`) break;
    }
    const expectedProfilePath=`/people/profile/${encodeURIComponent(profileCredentials.username)}/`;
    const profileRequestMatches=request=>{
      try {
        const url=new URL(request.url);const params=url.searchParams;
        // The profile consumer omits metadata-only so v4 preserves GeoNode's
        // legacy visibility rules for the mixed resource collection.
        return url.pathname==='/api/v4/resources/' &&
          params.get('filter[owner]')===profileCredentials.username &&
          !params.has('filter[metadata-only]') &&
          params.get('page[number]')==='1' && params.get('page[size]')==='16' &&
          params.get('sort')==='-date' && params.get('include')==='owner,category,group';
      } catch { return false; }
    };
    const liveProfileStart=Date.now();let liveProfileRequests=[];
    do {
      await sleep(250);
      liveProfileRequests=Array.from(apiRequests.values()).filter(request=>{
        try { return new URL(request.url).searchParams.get('filter[owner]')===profileCredentials.username; }
        catch { return false; }
      });
      if(liveProfileRequests.some(request=>request.status===200&&request.finished)) break;
    } while(Date.now()-liveProfileStart<25000);
    const acceptedRequest=liveProfileRequests.find(request=>request.status===200&&request.finished)||liveProfileRequests.at(-1);
    const acceptedUrl=acceptedRequest?.url?new URL(acceptedRequest.url):null;
    let payload=null,payloadError=null;
    if(acceptedRequest?.status===200&&acceptedRequest.finished) {
      try {
        const response=await call('Network.getResponseBody',{requestId:acceptedRequest.requestId});
        const body=response.base64Encoded?Buffer.from(response.body,'base64').toString('utf8'):response.body;
        payload=JSON.parse(body);
      } catch(error) { payloadError=String(error?.message||error); }
    }
    const liveProfileView=await evaluate(`(()=>{const text=document.body?.innerText||'';return {path:location.pathname,
      pageLabelNaN:/page\\s+\\d+\\s+of\\s+NaN/i.test(text),pageLoadingError:/Page Loading Error/i.test(text),
      text:text.slice(-700)};})()`);
    const pageMeta=payload?.meta?.page||null;
    const profileAcceptance={
      loginReachedProfile:authenticatedPath===expectedProfilePath,
      path:liveProfileView?.path??null,
      requestStatus:acceptedRequest?.status??null,
      owner:acceptedUrl?.searchParams.get('filter[owner]')??null,
      page:acceptedUrl?.searchParams.get('page[number]')??null,
      pageSize:acceptedUrl?.searchParams.get('page[size]')??null,
      sort:acceptedUrl?.searchParams.get('sort')??null,
      include:acceptedUrl?.searchParams.get('include')??null,
      metadataOnly:acceptedUrl?.searchParams.get('filter[metadata-only]')??null,
      responseItems:Array.isArray(payload?.data)?payload.data.length:null,
      responsePage:pageMeta,
      attempts:liveProfileRequests.map(request=>({status:request.status,finished:request.finished})),
      responseBodyError:payloadError,
      legacyResourceCalls:legacyProfileRequests,
      pageLabelNaN:liveProfileView?.pageLabelNaN??false,
      pageLoadingError:liveProfileView?.pageLoadingError??false,
      elapsedMs:Date.now()-liveProfileStart
    };
    console.log('CATALOGUE authenticated synthetic profile',JSON.stringify(profileAcceptance));
    const exactRequest=acceptedRequest&&profileRequestMatches(acceptedRequest);
    if(!profileAcceptance.loginReachedProfile||profileAcceptance.path!==expectedProfilePath||
       acceptedRequest?.status!==200||!acceptedRequest.finished||!exactRequest||
       !Array.isArray(payload?.data)||!pageMeta||pageMeta.number!==1||pageMeta.size!==16||
       pageMeta.total!==0||payload.data.length!==0||pageMeta.pages<1||payloadError||legacyProfileRequests.length||
       profileAcceptance.pageLabelNaN||profileAcceptance.pageLoadingError) failed=true;
    trackProfileRequests=false;
    await call('Network.clearBrowserCookies');
  }
  failures.length=0;
  apiRequests.clear();
  const bbox='-97.0312,-71.9654,97.0312,71.9654';
  await call('Page.navigate',{url:base+'/catalogue/#/?f=store-raster&f=dataset&extent='+encodeURIComponent(bbox)});
  const filterStart=Date.now();let filteredRequest;
  do {
    const matchingRequests=Array.from(apiRequests.values()).filter(({url})=>{
      const parsed=new URL(url);
      return parsed.searchParams.has('filter[bbox]') && parsed.searchParams.get('filter[subtypes]')==='raster';
    });
    filteredRequest=matchingRequests.find(({status,finished})=>status===200&&finished)||matchingRequests.reverse().find(({status})=>status!==null);
    if(filteredRequest?.status===200&&filteredRequest.finished || (filteredRequest?.status!==null && filteredRequest?.status!==undefined && ![500,502,503,504].includes(filteredRequest.status))) break;
    await sleep(250);
  } while(Date.now()-filterStart<20000);
  const filteredState=await waitForCards();
  const filteredUrl=filteredRequest?.url?new URL(filteredRequest.url):null;
  let filteredPayload=null,filteredPayloadError=null;
  if(filteredRequest?.status===200&&filteredRequest.finished) {
    try {
      const response=await call('Network.getResponseBody',{requestId:filteredRequest.requestId});
      const body=response.base64Encoded?Buffer.from(response.body,'base64').toString('utf8'):response.body;
      filteredPayload=JSON.parse(body);
    } catch(error) { filteredPayloadError=String(error?.message||error); }
  }
  const responseItems=Array.isArray(filteredPayload?.data)?filteredPayload.data:[];
  const datasetItems=responseItems.filter(item=>{
    const attributes=item?.attributes||{};
    return item?.type==='datasets'||item?.type==='dataset'||attributes['resource-type']==='dataset'||attributes.resource_type==='dataset';
  });
  const rasterItems=datasetItems.filter(item=>item?.attributes?.subtype==='raster');
  const visibleCardTexts=await evaluate("Array.from(document.querySelectorAll('.ms-resource-card')).map(card=>card.innerText.trim())");
  const visibleCardLinks=await evaluate("Array.from(document.querySelectorAll('.ms-resource-card')).map(card=>card.querySelector('a._absolute[href]')?.href||null).filter(Boolean)");
  const returnedTitles=rasterItems.map(item=>item?.attributes?.title).filter(title=>typeof title==='string'&&title);
  const visibleTitleMatches=returnedTitles.filter(title=>visibleCardTexts.some(text=>text.includes(title)));
  const returnedDetailRoutes=rasterItems.map(item=>item?.attributes?.['detail-url']).filter(route=>typeof route==='string'&&route).map(route=>{const url=new URL(route,base);return url.pathname+url.hash;});
  const visibleDetailRouteMatches=returnedDetailRoutes.filter(route=>visibleCardLinks.some(link=>{const url=new URL(link,base);return url.pathname+url.hash===route;}));
  const filterResult={
    status:filteredRequest?.status??null,
    bbox:filteredUrl?.searchParams.get('filter[bbox]')??null,
    subtype:filteredUrl?.searchParams.get('filter[subtypes]')??null,
    legacyExtent:filteredUrl?.searchParams.has('extent')??false,
    responseItems:responseItems.length,
    datasetItems:datasetItems.length,
    rasterItems:rasterItems.length,
    allItemsAreRaster:responseItems.length>0&&rasterItems.length===responseItems.length,
    visibleTitleMatches,
    visibleDetailRouteMatches,
    responseBodyError:filteredPayloadError,
    pageLoadingError:await evaluate("document.body?.innerText.includes('Page Loading Error')??false"),
    visibleCards:filteredState.cards??0,
    elapsedMs:Date.now()-filterStart
  };
  console.log('CATALOGUE bbox filter',JSON.stringify(filterResult));
  if(filterResult.status!==200||filterResult.bbox!==bbox||filterResult.subtype!=='raster'||filterResult.legacyExtent||filterResult.responseItems===0||filterResult.datasetItems===0||filterResult.rasterItems===0||!filterResult.allItemsAreRaster||filterResult.visibleTitleMatches.length===0||filterResult.visibleDetailRouteMatches.length===0||filterResult.responseBodyError||filterResult.pageLoadingError||filterResult.visibleCards===0) failed=true;
  failures.length=0;
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:3,mobile:true});
  await call('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:5});
  await call('Page.navigate',{url:base+'/catalogue/#/'});const mobile=await waitForCards();
  console.log('CATALOGUE mobile ready',JSON.stringify(mobile));
  const point=await evaluate(`(()=>{const c=Array.from(document.querySelectorAll('.ms-resource-card')).find(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight;});if(!c)return null;const a=c.querySelector('a._absolute[href]')||c.querySelector('a[href]');const r=(a||c).getBoundingClientRect();const top=Math.max(0,r.top);const x=Math.max(0,Math.min(innerWidth-1,Math.round(r.left+r.width/2)));const y=Math.max(0,Math.min(innerHeight-1,Math.round(top+Math.min(80,r.height/3,Math.max(0,innerHeight-1-top)))));const grid=c.closest('.ms-resources-container-grid');const existingMask=grid?.querySelector(':scope > ._overlay')||null;let syntheticLoadingMask=false;if(grid&&!existingMask){const mask=document.createElement('div');mask.className='_absolute _fill _overlay _corner-tl';mask.dataset.catalogueDiagnosticMask='true';grid.append(mask);syntheticLoadingMask=true;}const loadingMask=grid?.querySelector(':scope > ._overlay')||null;const hit=document.elementFromPoint(x,y);return {x,y,href:a?.href,target:a?.target||'_self',interactive:c.classList.contains('_interactive'),active:c.classList.contains('_active'),loadingMaskPresent:!!loadingMask,syntheticLoadingMask,hitWithinCard:!!hit&&c.contains(hit),hitTag:hit?.tagName??null,hitClass:typeof hit?.className==='string'?hit.className:null};})()`);
  console.log('CATALOGUE mobile target',JSON.stringify(point),'page',JSON.stringify(await snapshot()));
  if(point) console.log('CATALOGUE mobile overlay hit',JSON.stringify({loadingMaskPresent:point.loadingMaskPresent,syntheticLoadingMask:point.syntheticLoadingMask,hitWithinCard:point.hitWithinCard,hitTag:point.hitTag,hitClass:point.hitClass}));
  if(point){
    windowOpenEvents.length=0;
    const frameTree=await call('Page.getFrameTree');
    mainFrameId=frameTree.frameTree.frame.id;
    mobileNavigations.length=0;
    const before=await evaluate('location.pathname+location.hash');
    const tap=async()=>{await call('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:point.x,y:point.y}]});await call('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await sleep(3000);};
    await tap();const first=await evaluate('location.pathname+location.hash');
    const expected=point.href?new URL(point.href,base).pathname+new URL(point.href,base).hash:null;
    const observed=mobileNavigations.map(url=>{const parsed=new URL(url,base);return parsed.pathname+parsed.hash;});
    const targetNavigationCount=observed.filter(url=>url===expected).length;
    const navigationResult={before,first,expected,observed,targetNavigationCount,windowOpenEvents,interactive:point.interactive,active:point.active};
    console.log('CATALOGUE mobile navigation',JSON.stringify(navigationResult));
    if(!point.interactive||!point.loadingMaskPresent||!point.hitWithinCard||first===before||!expected||first!==expected||targetNavigationCount!==1) failed=true;
  } else failed=true;
  console.log('CATALOGUE mobile errors',JSON.stringify(failures.slice(0,12)));
  if(failed && process.env.CHECK_CATALOGUE_STRICT==='1') throw Error('Cold homepage or first touch failed');
} finally {ws?.close();chrome.kill();await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:500});}
