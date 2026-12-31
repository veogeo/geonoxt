import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.V4_IT_API_BASE;
const apiAddress = process.env.V4_IT_API_ADDRESS;
const browserUsername = process.env.V4_IT_BROWSER_USERNAME;
const browserPassword = process.env.V4_IT_BROWSER_PASSWORD;
const groupSlug = process.env.V4_IT_GROUP_SLUG;
const groupTitle = process.env.V4_IT_GROUP_TITLE;
const groupDescription = process.env.V4_IT_GROUP_DESCRIPTION;
const categorySlug = process.env.V4_IT_CATEGORY_SLUG;
const categoryName = process.env.V4_IT_CATEGORY_NAME;
const profileUsername = process.env.V4_IT_PROFILE_USERNAME;
const profileTitle = process.env.V4_IT_PROFILE_TITLE;
const profileSearchTerm = process.env.V4_IT_PROFILE_SEARCH_TERM;
if (![base, apiAddress, browserUsername, browserPassword, groupSlug, groupTitle, groupDescription, categorySlug, categoryName,
  profileUsername, profileTitle, profileSearchTerm].every(Boolean)) {
  throw new Error('The disposable profile/group browser fixture is not configured');
}

const dir = await mkdtemp(join(tmpdir(), 'v4-group-browser-'));
const chrome = spawn('google-chrome', [
  '--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server', '--window-size=1440,1000',
  `--host-resolver-rules=MAP api ${apiAddress}`,
  '--remote-debugging-port=9222', `--user-data-dir=${dir}`, 'about:blank',
], { stdio: 'ignore' });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;

try {
  let tab;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      tab = await (await fetch('http://127.0.0.1:9222/json/new?about:blank', { method: 'PUT' })).json();
      break;
    } catch {
      await sleep(1000);
    }
  }
  if (!tab) throw new Error('Chrome did not start');
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });

  let id = 0;
  const pending = new Map();
  const requests = new Map();
  const oldApiCalls = [];
  const consoleErrors = [];
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Network.requestWillBeSent') {
      const url = new URL(message.params.request.url);
      const request = { path: url.pathname, search: url.search, status: null };
      requests.set(message.params.requestId, request);
      if (
        /^\/api(?:\/v2)?\/(?:groups|group_profile|groupcategory)(?:\/|$)/.test(url.pathname) ||
        /^\/api\/v2\/users\/[^/]+\/groups(?:\/|$)/.test(url.pathname) ||
        /^\/api(?:\/v2)?\/base(?:\/|$)/.test(url.pathname)
      ) {
        oldApiCalls.push(`${url.pathname}${url.search}`);
      }
    }
    if (message.method === 'Network.responseReceived' && requests.has(message.params.requestId)) {
      requests.get(message.params.requestId).status = message.params.response.status;
    }
    if (message.method === 'Network.loadingFailed' && requests.has(message.params.requestId)) {
      requests.get(message.params.requestId).status = `failed: ${message.params.errorText}`;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      const exception = message.params.exceptionDetails;
      consoleErrors.push((exception?.exception?.description || exception?.text || 'JavaScript exception').slice(0, 400));
    }
    if (message.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(message.params.type)) {
      consoleErrors.push(message.params.args.map(argument => argument.value || argument.description || '').join(' ').slice(0, 400));
    }
    if (message.id && pending.has(message.id)) {
      const [resolve, reject] = pending.get(message.id);
      pending.delete(message.id);
      message.error ? reject(new Error(message.error.message)) : resolve(message.result);
    }
  };
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const requestId = ++id;
    pending.set(requestId, [resolve, reject]);
    ws.send(JSON.stringify({ id: requestId, method, params }));
  });
  const evaluate = async expression => (await call('Runtime.evaluate', {
    expression, returnByValue: true,
  })).result?.value;
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');
  await call('Network.setCacheDisabled', { cacheDisabled: true });
  // The runtime defaults to API_LOCKDOWN; use the disposable admin for list reads.
  const authorization = Buffer.from(`${browserUsername}:${browserPassword}`).toString('base64');
  await call('Network.setExtraHTTPHeaders', { headers: { Authorization: `Basic ${authorization}` } });

  const visit = async (path, expectedText, label, expectedRequest) => {
    requests.clear();
    await call('Page.navigate', { url: new URL(path, base).toString() });
    let body = '';
    for (let attempt = 0; attempt < 45; attempt += 1) {
      await sleep(1000);
      body = await evaluate('document.body?.innerText || ""') || '';
      const matched = [...requests.values()].some(expectedRequest);
      if (body.includes(expectedText) && matched) break;
    }
    const matched = [...requests.values()].filter(expectedRequest);
    const ok = body.includes(expectedText) && matched.some(request => request.status === 200);
    const result = {
      visibleText: body.includes(expectedText),
      api: matched.map(request => `${request.path}${request.search} ${request.status}`),
    };
    if (!ok) {
      result.page = await evaluate(`({url: location.href, title: document.title, body: (document.body?.innerText || '').slice(0, 1200)})`);
      result.observedApi = [...requests.values()]
        .filter(request => request.path.startsWith('/api/'))
        .map(request => `${request.path}${request.search} ${request.status}`);
      result.apiResponses = [];
      for (const [requestId, request] of requests) {
        if (!expectedRequest(request)) continue;
        try {
          const response = await call('Network.getResponseBody', { requestId });
          result.apiResponses.push({ path: request.path, body: response.body.slice(0, 1800) });
        } catch (error) {
          result.apiResponses.push({ path: request.path, error: String(error).slice(0, 180) });
        }
      }
      result.legacyApiCalls = oldApiCalls.slice(-20);
      result.consoleErrors = consoleErrors.slice(-12);
    }
    console.log('BROWSER', label, ok ? 'OK' : 'FAIL', JSON.stringify(result));
    if (!ok) throw new Error(`${label} did not render its synthetic fixture through API v4`);
    return body;
  };

  const groupListBody = await visit(
    `/groups/?title__icontains=${encodeURIComponent(groupTitle)}`,
    groupTitle,
    'group list',
    request => request.path === '/api/v4/groups/' &&
      new URLSearchParams(request.search).get('filter[search]') === groupTitle,
  );
  if (!/total\s*:\s*1/i.test(groupListBody)) {
    throw new Error(`The synthetic group count is incorrect: ${groupListBody.slice(0, 1200)}`);
  }
  if (!/\bpage\s*1\s+of\s+1\b/i.test(groupListBody)) {
    throw new Error(`The synthetic group pagination is incorrect: ${groupListBody.slice(0, 1200)}`);
  }
  await visit(
    '/groups/categories/',
    categoryName,
    'group category list',
    request => request.path === '/api/v4/group-categories/',
  );
  await visit(
    `/groups/categories/${categorySlug}/`,
    groupDescription,
    'group category detail',
    request => request.path === '/api/v4/groups/' && request.search.includes(categorySlug),
  );
  await call('Page.navigate', { url: new URL(`/groups/group/${groupSlug}/`, base).toString() });
  let groupDetail = '';
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await sleep(500);
    groupDetail = await evaluate('document.body?.innerText || ""') || '';
    if (groupDetail.includes(groupTitle) && groupDetail.includes(categoryName)) break;
  }
  const groupDetailOk = groupDetail.includes(groupTitle) && groupDetail.includes(categoryName);
  console.log('BROWSER group detail', groupDetailOk ? 'OK' : 'FAIL', JSON.stringify({
    group: groupDetail.includes(groupTitle), category: groupDetail.includes(categoryName),
  }));
  if (!groupDetailOk) throw new Error('The synthetic group detail page did not render its category');

  const profilePage = query => `/people/profile/${encodeURIComponent(profileUsername)}/?${query}`;
  const profileV4Request = (resourceType, pageNumber = '1') => request => {
    if (request.path !== '/api/v4/resources/') return false;
    const params = new URLSearchParams(request.search);
    return params.get('filter[owner]') === profileUsername &&
      params.get('filter[search]') === profileSearchTerm &&
      params.get('page[size]') === '16' && params.get('page[number]') === pageNumber &&
      params.get('include') === 'owner,category,group' &&
      (!resourceType || params.get('filter[resource-types]') === resourceType);
  };
  const profileQuery = new URLSearchParams({
    title__icontains: profileSearchTerm,
    abstract__icontains: profileSearchTerm,
    purpose__icontains: profileSearchTerm,
    f_method: 'or',
    limit: '16',
    offset: '0',
  }).toString();
  const profileTarget = profilePage(profileQuery);
  const loginUrl = new URL('/account/login/', base);
  loginUrl.searchParams.set('next', profileTarget);
  await call('Page.navigate', { url: loginUrl.toString() });
  let loginFormReady = false;
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await sleep(500);
    loginFormReady = await evaluate("Boolean(document.querySelector('form[action*=login] input[type=password]'))");
    if (loginFormReady) break;
  }
  if (!loginFormReady) {
    throw new Error('The synthetic browser could not find the GeoNode login form for the profile check');
  }
  const loginSubmitted = await evaluate(`(() => {
    const form = document.querySelector('form[action*="login"]');
    const login = form?.querySelector('input[name="login"], input[name="username"], input[type="email"]');
    const password = form?.querySelector('input[name="password"], input[type="password"]');
    if (!form || !login || !password) return false;
    login.value = ${JSON.stringify(browserUsername)};
    password.value = ${JSON.stringify(browserPassword)};
    for (const input of [login, password]) {
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
    form.requestSubmit();
    return true;
  })()`);
  if (!loginSubmitted) {
    throw new Error('The synthetic browser could not submit the GeoNode login form for the profile check');
  }
  let profileSessionReady = false;
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await sleep(500);
    profileSessionReady = await evaluate(`new URL(location.href).pathname === ${JSON.stringify(`/people/profile/${encodeURIComponent(profileUsername)}/`)}`);
    if (profileSessionReady) break;
  }
  console.log('BROWSER profile session', profileSessionReady ? 'OK' : 'FAIL');
  if (!profileSessionReady) {
    throw new Error('The synthetic browser did not establish a session for the profile check');
  }
  const profileBody = await visit(
    profileTarget,
    profileTitle,
    'profile resource list and OR search',
    profileV4Request(null),
  );
  if (!/total\s*:\s*1/i.test(profileBody) || !/\bpage\s*1\s+of\s+1\b/i.test(profileBody)) {
    throw new Error(`The synthetic profile resource count or pagination is incorrect: ${profileBody.slice(0, 1200)}`);
  }

  const typedProfileQuery = new URLSearchParams({
    title__icontains: profileSearchTerm,
    abstract__icontains: profileSearchTerm,
    purpose__icontains: profileSearchTerm,
    f_method: 'or',
    type__in: 'dataset',
    limit: '16',
    offset: '0',
  }).toString();
  const typedProfileBody = await visit(
    profilePage(typedProfileQuery),
    profileTitle,
    'profile dataset filter',
    profileV4Request('dataset'),
  );
  if (!/total\s*:\s*1/i.test(typedProfileBody)) {
    throw new Error(`The synthetic profile dataset filter did not keep its resource: ${typedProfileBody.slice(0, 1200)}`);
  }

  const outOfRangeQuery = new URLSearchParams({
    title__icontains: profileSearchTerm,
    abstract__icontains: profileSearchTerm,
    purpose__icontains: profileSearchTerm,
    f_method: 'or',
    type__in: 'dataset',
    limit: '16',
    offset: '16',
  }).toString();
  const outOfRangeBody = await visit(
    profilePage(outOfRangeQuery),
    profileTitle,
    'profile out-of-range pagination recovery',
    request => profileV4Request('dataset', '2')(request) || profileV4Request('dataset', '1')(request),
  );
  const profilePageNumbers = [...requests.values()]
    .filter(request => request.path === '/api/v4/resources/')
    .map(request => new URLSearchParams(request.search).get('page[number]'));
  if (!/\bpage\s*1\s+of\s+1\b/i.test(outOfRangeBody) ||
      !profilePageNumbers.includes('2') || !profilePageNumbers.includes('1')) {
    throw new Error(`The profile did not recover an out-of-range page: ${JSON.stringify(profilePageNumbers)}`);
  }
  if (oldApiCalls.length) throw new Error(`Legacy API calls remain in the browser: ${oldApiCalls.join(', ')}`);
  console.log('BROWSER legacy profile/group API calls', '0');
} finally {
  ws?.close();
  chrome.kill();
  await rm(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
}
