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
  let profileFaultMode = null;
  let profileFaultAttempts = 0;
  let profileSyntheticSuccessBody = null;
  const heldProfileFetchRequests = new Set();
  const fetchInterceptionErrors = [];
  let handleFetchPaused;
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Fetch.requestPaused' && handleFetchPaused) {
      handleFetchPaused(message.params).catch(error => {
        fetchInterceptionErrors.push(String(error).slice(0, 240));
      });
    }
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
  handleFetchPaused = async paused => {
    const url = new URL(paused.request.url);
    const params = url.searchParams;
    const exactProfileRequest = params.get('filter[metadata-only]') === 'false' &&
      params.get('page[size]') === '16' && params.get('page[number]') === '1' &&
      params.get('sort') === '-date' && params.get('include') === 'owner,category,group' &&
      !params.has('filter[search]');
    const isTargetProfileCollection = url.pathname === '/api/v4/resources/' &&
      params.get('filter[owner]') === profileUsername &&
      (params.get('filter[search]') === profileSearchTerm || exactProfileRequest);
    if (!profileFaultMode || !isTargetProfileCollection) {
      return call('Fetch.continueRequest', { requestId: paused.requestId });
    }
    profileFaultAttempts += 1;
    if (profileFaultAttempts <= 2) {
      const body = JSON.stringify({ errors: [{ status: '500', title: 'Synthetic transient error' }] });
      return call('Fetch.fulfillRequest', {
        requestId: paused.requestId,
        responseCode: 500,
        responseHeaders: [{ name: 'Content-Type', value: 'application/vnd.api+json' }],
        body: Buffer.from(body).toString('base64'),
      });
    }
    if (profileFaultMode === 'timeout') {
      heldProfileFetchRequests.add(paused.requestId);
      return;
    }
    return call('Fetch.fulfillRequest', {
      requestId: paused.requestId,
      responseCode: 200,
      responseHeaders: [{ name: 'Content-Type', value: 'application/vnd.api+json' }],
      body: Buffer.from(profileSyntheticSuccessBody).toString('base64'),
    });
  };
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
  const exactProfileV4Request = request => {
    if (request.path !== '/api/v4/resources/') return false;
    const params = new URLSearchParams(request.search);
    return params.get('filter[owner]') === profileUsername &&
      params.get('filter[metadata-only]') === 'false' &&
      params.get('page[size]') === '16' && params.get('page[number]') === '1' &&
      params.get('sort') === '-date' &&
      params.get('include') === 'owner,category,group' &&
      !params.has('filter[search]');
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
  if (!/\bpage\s*1\s+of\s+1\b/i.test(profileBody)) {
    throw new Error(`The synthetic profile pagination is incorrect: ${profileBody.slice(0, 1200)}`);
  }

  const exactProfileQuery = new URLSearchParams({
    metadata_only: 'false',
    include: 'owner,category,group',
    limit: '16',
    offset: '0',
  }).toString();
  await visit(
    profilePage(exactProfileQuery),
    profileTitle,
    'profile exact authenticated resource request',
    exactProfileV4Request,
  );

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
  if (!/\bpage\s*1\s+of\s+1\b/i.test(typedProfileBody)) {
    throw new Error(`The profile dataset filter did not keep its single page: ${typedProfileBody.slice(0, 1200)}`);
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

  const profileCollectionPattern = `${new URL(base).origin}/api/v4/resources/*`;
  await call('Fetch.enable', { patterns: [{ urlPattern: profileCollectionPattern, requestStage: 'Request' }] });
  try {
    profileSyntheticSuccessBody = JSON.stringify({
      data: [{
        type: 'resources',
        id: 'synthetic-profile-retry',
        attributes: {
          title: profileTitle,
          abstract: profileSearchTerm,
          'resource-type': 'dataset',
          'detail-url': '/datasets/synthetic-profile-retry/',
          'thumbnail-url': '',
          'is-approved': true,
          'is-published': true,
        },
        relationships: {
          owner: { data: { type: 'users', id: 'synthetic-profile-user' } },
          category: { data: null },
          group: { data: null },
        },
      }],
      included: [{
        type: 'users',
        id: 'synthetic-profile-user',
        attributes: { username: profileUsername },
      }],
      links: {},
      meta: { page: { number: 1, size: 16, total: 1, pages: 1 } },
    });
    profileFaultMode = 'retry-success';
    profileFaultAttempts = 0;
    const retriedExactProfileBody = await visit(
      profilePage(exactProfileQuery),
      profileTitle,
      'exact profile retries two 500s then succeeds',
      exactProfileV4Request,
    );
    const exactRetryStatuses = [...requests.values()]
      .filter(exactProfileV4Request)
      .map(request => request.status);
    if (!/\bpage\s*1\s+of\s+1\b/i.test(retriedExactProfileBody) ||
        profileFaultAttempts !== 3 || exactRetryStatuses.filter(status => status === 500).length !== 2 ||
        exactRetryStatuses.filter(status => status === 200).length !== 1) {
      throw new Error(`The exact profile request did not recover after two transient failures: ${JSON.stringify({ profileFaultAttempts, exactRetryStatuses })}`);
    }
    console.log('BROWSER exact profile retry 500->500->200 OK');

    profileFaultAttempts = 0;
    const retriedProfileBody = await visit(
      profileTarget,
      profileTitle,
      'profile retries two 500s then succeeds',
      profileV4Request(null),
    );
    const retryStatuses = [...requests.values()]
      .filter(profileV4Request(null))
      .map(request => request.status);
    if (!/\bpage\s*1\s+of\s+1\b/i.test(retriedProfileBody) ||
        profileFaultAttempts !== 3 || retryStatuses.filter(status => status === 500).length !== 2 ||
        retryStatuses.filter(status => status === 200).length !== 1) {
      throw new Error(`The profile did not recover after two transient failures: ${JSON.stringify({ profileFaultAttempts, retryStatuses })}`);
    }
    console.log('BROWSER profile transient retry 500->500->200 OK');

    profileFaultMode = 'timeout';
    profileFaultAttempts = 0;
    requests.clear();
    await call('Page.navigate', { url: new URL(profileTarget, base).toString() });
    let terminalState = null;
    for (let attempt = 0; attempt < 20; attempt += 1) {
      await sleep(500);
      terminalState = await evaluate(`(() => {
        const root = document.querySelector('.resourcebase-snippet');
        return {
          error: Boolean(root?.querySelector('[role="alert"]')),
          loading: Boolean(root?.querySelector('[role="status"]')),
          body: document.body?.innerText || ''
        };
      })()`);
      if (terminalState?.error && !terminalState.loading) break;
    }
    const timedOutProfileRequests = [...requests.values()].filter(profileV4Request(null));
    const pendingProfileRequests = timedOutProfileRequests.filter(request => request.status === null);
    if (profileFaultAttempts !== 3 || !terminalState?.error || terminalState.loading ||
        !/\bpage\s*1\s+of\s+1\b/i.test(terminalState.body) || pendingProfileRequests.length) {
      throw new Error(`The final profile timeout did not settle into its error state: ${JSON.stringify({
        profileFaultAttempts,
        terminalState: terminalState && { error: terminalState.error, loading: terminalState.loading, body: terminalState.body.slice(0, 500) },
        pendingProfileRequests: pendingProfileRequests.length,
        requestStatuses: timedOutProfileRequests.map(request => request.status),
      })}`);
    }
    console.log('BROWSER profile final timeout settles loading/error', 'OK');

    profileFaultMode = 'retry-success';
    profileFaultAttempts = 0;
    requests.clear();
    const retryClicked = await evaluate(`(() => {
      const button = document.querySelector('.resourcebase-snippet [ng-click="retry_resource_query()"]');
      if (!button) return false;
      button.click();
      return true;
    })()`);
    if (!retryClicked) throw new Error('The profile error state did not expose a retry button');
    let manualRetryState = null;
    for (let attempt = 0; attempt < 20; attempt += 1) {
      await sleep(500);
      manualRetryState = await evaluate(`(() => {
        const root = document.querySelector('.resourcebase-snippet');
        return {
          error: Boolean(root?.querySelector('[role="alert"]')),
          loading: Boolean(root?.querySelector('[role="status"]')),
          body: document.body?.innerText || ''
        };
      })()`);
      if (manualRetryState?.body.includes(profileTitle) && !manualRetryState.loading) break;
    }
    const manualRetryStatuses = [...requests.values()]
      .filter(profileV4Request(null))
      .map(request => request.status);
    if (profileFaultAttempts !== 3 || manualRetryState?.error || manualRetryState?.loading ||
        !manualRetryState?.body.includes(profileTitle) ||
        manualRetryStatuses.filter(status => status === 500).length !== 2 ||
        manualRetryStatuses.filter(status => status === 200).length !== 1) {
      throw new Error(`The retry button did not recover the profile after timeout: ${JSON.stringify({
        profileFaultAttempts,
        manualRetryStatuses,
        manualRetryState: manualRetryState && { error: manualRetryState.error, loading: manualRetryState.loading },
      })}`);
    }
    console.log('BROWSER profile manual retry after terminal error', 'OK');
    if (fetchInterceptionErrors.length) {
      throw new Error(`The profile request fault interception failed: ${fetchInterceptionErrors.join('; ')}`);
    }
  } finally {
    profileFaultMode = null;
    for (const requestId of heldProfileFetchRequests) {
      try {
        await call('Fetch.failRequest', { requestId, errorReason: 'Aborted' });
      } catch {
        // A timed-out browser request may already have released its interception ID.
      }
    }
    heldProfileFetchRequests.clear();
    await call('Fetch.disable').catch(() => {});
  }
  if (oldApiCalls.length) throw new Error(`Legacy API calls remain in the browser: ${oldApiCalls.join(', ')}`);
  console.log('BROWSER legacy profile/group API calls', '0');
} finally {
  ws?.close();
  chrome.kill();
  await rm(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
}
