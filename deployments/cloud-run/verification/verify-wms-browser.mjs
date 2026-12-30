// Verify real browser reuse of the public WMS tiles in map 65.
import {spawn} from 'node:child_process';
import {mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const chromeBin = process.env.CHROME_BIN || (process.platform === 'darwin'
    ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' : 'google-chrome');
const mapUrl = (process.env.BASE_URL || 'https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app')
    .replace(/\/$/, '') + '/catalogue/#/map/65';
const dir = await mkdtemp(join(tmpdir(), 'noxt-wms-proof-'));
const chrome = spawn(chromeBin, ['--headless=new', '--no-sandbox', '--disable-dev-shm-usage',
    '--no-first-run', '--remote-debugging-port=0', '--user-data-dir=' + dir, 'about:blank'],
    {stdio: ['ignore', 'ignore', 'pipe']});
let stderr = '', ws, phase = 0;
chrome.stderr.on('data', data => { stderr += data; });
const records = [], requests = new Map(), pending = new Map();
let id = 0;
try {
    let endpoint;
    for (let i = 0; i < 100 && !(endpoint = stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/)); i++) await sleep(100);
    if (!endpoint) throw Error('Chrome debugging endpoint unavailable');
    const origin = new URL(endpoint[1]).origin.replace('ws:', 'http:');
    const tabs = await (await fetch(origin + '/json/list')).json();
    ws = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
    const call = (method, params = {}) => new Promise((resolve, reject) => {
        const n = ++id; pending.set(n, [resolve, reject]); ws.send(JSON.stringify({id: n, method, params}));
    });
    ws.onmessage = event => {
        const msg = JSON.parse(event.data);
        if (msg.id && pending.has(msg.id)) {
            const [resolve, reject] = pending.get(msg.id); pending.delete(msg.id);
            msg.error ? reject(Error(msg.error.message)) : resolve(msg.result);
            return;
        }
        const p = msg.params || {};
        if (msg.method === 'Network.requestWillBeSent') {
            let url;
            try { url = new URL(p.request.url); } catch { return; }
            const operation = [...url.searchParams].find(([key]) => key.toLowerCase() === 'request')?.[1];
            if (!url.hostname.includes('geoserver') || !url.pathname.endsWith('/ows') || operation?.toLowerCase() !== 'getmap') return;
            // Keep URLs in memory for comparison and never print them.
            const record = {phase, url: url.href}; records.push(record); requests.set(p.requestId, record);
        }
        const record = requests.get(p.requestId);
        if (!record) return;
        if (msg.method === 'Network.requestServedFromCache') record.cached = true;
        if (msg.method === 'Network.responseReceived') {
            record.status = p.response.status; record.disk = p.response.fromDiskCache;
            const headers = p.response.headers || {};
            const cacheHeader = Object.entries(headers).find(([key]) => key.toLowerCase() === 'cache-control');
            record.cacheControl = cacheHeader?.[1] || '';
        }
        if (msg.method === 'Network.responseReceivedExtraInfo') record.wireStatus = p.statusCode;
        if (msg.method === 'Network.loadingFinished') record.bytes = p.encodedDataLength;
        if (msg.method === 'Network.loadingFailed') record.failed = true;
    };
    const settle = async p => {
        const start = Date.now(); let lastCount = 0, lastChange = start;
        while (Date.now() - start < 75000) {
            await sleep(500);
            const count = records.filter(record => record.phase === p && (record.bytes !== undefined || record.failed)).length;
            if (count !== lastCount) { lastCount = count; lastChange = Date.now(); }
            if (count >= 2 && Date.now() - lastChange > 3000) return;
        }
        throw Error('Timed out waiting for WMS tiles in phase ' + p);
    };
    await call('Network.enable'); await call('Page.enable');
    await call('Network.setCacheDisabled', {cacheDisabled: false});
    phase = 1; await call('Page.navigate', {url: mapUrl}); await settle(1);
    await call('Page.navigate', {url: 'about:blank'}); await sleep(700);
    phase = 2; await call('Page.navigate', {url: mapUrl}); await settle(2);
    phase = 3; await call('Page.reload', {ignoreCache: false}); await settle(3);
    const initial = records.filter(r => r.phase === 1 && r.status === 200 && !r.failed);
    if (!initial.length) throw Error('No successful cold WMS tiles');
    const urls = new Set(initial.map(r => r.url));
    for (const p of [1, 2, 3]) {
        const all = records.filter(r => r.phase === p);
        const repeat = all.filter(r => urls.has(r.url));
        const local = repeat.filter(r => !r.failed && r.status === 200 && r.wireStatus !== 304
            && (r.cached || r.disk || r.bytes === 0));
        const network304 = repeat.filter(r => r.wireStatus === 304).length;
        const notReused = repeat.filter(r => r.failed || (!local.includes(r) && r.wireStatus !== 304));
        console.log('WMS_BROWSER_CACHE', JSON.stringify({phase: p, requests: all.length,
            repeated: repeat.length, locallyReused: local.length, network304,
            notReused: notReused.map(r => ({status: r.status, wireStatus: r.wireStatus,
                failed: Boolean(r.failed), cached: Boolean(r.cached), disk: Boolean(r.disk),
                bytes: r.bytes, cacheControl: r.cacheControl}))}));
        if (p > 1 && (!repeat.length || notReused.length)) {
            throw Error('Repeated public tiles were neither reused locally nor revalidated with HTTP 304 in phase ' + p);
        }
    }
} finally {
    ws?.close(); chrome.kill();
    await rm(dir, {recursive: true, force: true, maxRetries: 5, retryDelay: 500});
}
