import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
import assert from 'node:assert/strict';
const source=await readFile(new URL('veogeo/src/client/js/noxt/oidc/OidcTokenUtils.js', 'file://' + process.argv[2].replace(/\/$/, '') + '/'),'utf8');
const discovery={issuer:'https://idp.example/',authorization_endpoint:'https://idp.example/authorize',token_endpoint:'https://idp.example/token'};
const config={enabled:true,client_id:'test-client',discovery_uri:'https://idp.example/discovery',redirect_uri:'https://example.test/catalogue/',audience:'geoserver',require_login:false,has_session:false};
const jwt=(exp,tag)=>'header.'+Buffer.from(JSON.stringify({iss:discovery.issuer,aud:config.audience,exp,tag})).toString('base64url')+'.signature';
for (const scenario of ['rotate','reject','public','stale-callback']) {
 const storage=new Map(), key='geonode:oidc:token:'+encodeURIComponent(discovery.issuer)+':'+encodeURIComponent(config.client_id);
 const old=jwt(Math.floor(Date.now()/1000)+20,'old'),fresh=jwt(Math.floor(Date.now()/1000)+3600,'new');
 let href='https://example.test/catalogue/',redirect,posts=0;
 if(['rotate','reject'].includes(scenario))storage.set(key,JSON.stringify({access_token:old,refresh_token:'old-refresh',expires_at:Date.now()+20000}));
 if(scenario==='stale-callback') {href+='?code=stale&state=wrong';storage.set('geonode:oidc:flow',JSON.stringify({state:'old',verifier:'old'}));}
 const location={get href(){return href},set href(v){href=v},get origin(){return new URL(href).origin},get pathname(){return new URL(href).pathname},assign:u=>redirect=u,replace:u=>redirect=u};
 globalThis.window={location,crypto:webcrypto,history:{state:null,replaceState:(_s,_t,u)=>href=u}};
 globalThis.document={title:'test'};
 globalThis.sessionStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 globalThis.fetch=async(url,options={})=>{
  if(url===config.discovery_uri)return {ok:true,json:async()=>discovery};
  assert.equal(url,discovery.token_endpoint);posts++;
  assert.equal(options.body.get('grant_type'),'refresh_token');
  assert.equal(options.body.get('refresh_token'),'old-refresh');
  return scenario==='reject'?{ok:false,status:400,json:async()=>({error:'invalid_grant'})}:
   {ok:true,json:async()=>({access_token:fresh,refresh_token:'new-refresh',token_type:'Bearer',expires_in:3600})};
 };
 const mod=await import('data:text/javascript;base64,'+Buffer.from(source+'\n//'+scenario).toString('base64'));
 if(scenario==='rotate') {
  const r=await mod.refreshOidcAccessTokenIfNeeded(config,old);
  assert.equal(r.access_token,fresh);assert.equal(JSON.parse(storage.get(key)).refresh_token,'new-refresh');assert.equal(posts,1);
 } else if(scenario==='reject') {
  const r=await mod.refreshOidcAccessTokenIfNeeded(config,old);
  assert.equal(r,null);assert.equal(storage.has(key),false);assert.equal(posts,1);
 } else {
  const r=await mod.getOidcAccessToken(config,{allowSilentAuthorization:true});
  assert.equal(r,null);assert.equal(posts,0);assert.equal(redirect,undefined);
  if(scenario==='stale-callback')assert.equal(href,config.redirect_uri);
 }
 console.log('MAPSTORE_AUDIT',scenario,'PASS');
}
