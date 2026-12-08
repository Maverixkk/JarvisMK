// Jarvis browser extension: connects to Jarvis on this PC (127.0.0.1 only) and does what he asks in the browser.
// token.js (written by Jarvis) holds the port and the secret that proves this is the extension.

let CFG = null;              // {port, token}
let ws = null;
const state = { connected: false, denied: false, noKey: false };

async function loadCfg() {
  if (CFG) return CFG;
  try {
    const txt = await (await fetch(chrome.runtime.getURL('token.js'), { cache: 'no-store' })).text();
    const port = +(txt.match(/port:\s*(\d+)/) || [])[1];
    const token = (txt.match(/token:\s*"([0-9a-f]{32})"/) || [])[1];
    if (port && token) { CFG = { port, token }; state.noKey = false; return CFG; }
  } catch (e) { /* not written yet: Jarvis hasn't run since this was installed */ }
  state.noKey = true;
  return null;
}

function browserName() {
  const ua = navigator.userAgent;
  const brands = ((navigator.userAgentData || {}).brands || []).map(b => b.brand)
    .filter(b => !/chromium|not.?a.?brand/i.test(b));
  if (/OPR\//.test(ua)) return brands.find(b => /opera/i.test(b)) || 'Opera';
  return brands[0] || (/Edg\//.test(ua) ? 'Edge' : 'Chrome');
}

async function saveStatus() {
  try { await chrome.storage.local.set({ status: { ...state, at: Date.now() } }); } catch (e) {}
}

async function send(obj) {
  if (ws && ws.readyState === 1 && state.connected) { ws.send(JSON.stringify(obj)); return true; }
  return false;
}

async function pushEvent(kind, data) {
  const msg = { type: 'event', kind, data };
  if (await send(msg)) return;
  const { pending = [] } = await chrome.storage.local.get('pending');   // Jarvis is off: keep it for later
  pending.push(msg);
  await chrome.storage.local.set({ pending: pending.slice(-300) });
}

async function flush() {
  const { pending = [] } = await chrome.storage.local.get('pending');
  if (!pending.length) return;
  for (const m of pending) ws.send(JSON.stringify(m));
  await chrome.storage.local.set({ pending: [] });
}

let connecting = false;                 // (the timer and the alarm could both start a connection: two at once)
async function connect() {
  if (connecting || (ws && ws.readyState <= 1)) return;
  connecting = true;
  let cfg;
  try { cfg = await loadCfg(); } finally { connecting = false; }
  if (!cfg) { saveStatus(); return; }
  if (ws && ws.readyState <= 1) return;
  let sock;
  try { sock = new WebSocket(`ws://127.0.0.1:${cfg.port}/jarvis`); } catch (e) { return; }
  ws = sock;
  sock.onopen = () => sock.send(JSON.stringify({ type: 'hello', token: cfg.token, browser: browserName() }));
  sock.onmessage = async (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.type === 'welcome') { state.connected = true; state.denied = false; saveStatus(); flush(); }
    else if (m.type === 'denied') { state.denied = true; CFG = null; saveStatus(); }
    else if (m.type === 'cmd') {
      let reply;
      try { reply = { type: 'reply', id: m.id, ok: true, result: await run(m.cmd, m.args || {}) }; }
      catch (e) { reply = { type: 'reply', id: m.id, ok: false, error: String((e && e.message) || e) }; }
      if (sock.readyState === 1) sock.send(JSON.stringify(reply));
    }
  };
  sock.onclose = () => { if (ws === sock) ws = null; state.connected = false; saveStatus(); };
  sock.onerror = () => {};
}

// stay connected: a message every 20 s keeps the extension awake; the alarm wakes it if the browser put it to sleep
setInterval(() => { if (ws && ws.readyState === 1) ws.send('{"type":"ping"}'); else connect(); }, 20000);
chrome.alarms.create('jarvis', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(() => connect());
chrome.runtime.onStartup.addListener(() => connect());
chrome.runtime.onInstalled.addListener(() => connect());
connect();

// ── things Jarvis can ask for ────────────────────────────────────────────────────────────────────────────────
const wait = ms => new Promise(r => setTimeout(r, ms));

async function inTab(tabId, func, args = [], world = 'ISOLATED') {
  const [r] = await chrome.scripting.executeScript({ target: { tabId }, func, args, world });
  return r ? r.result : undefined;
}

function pageInfo(withText) {
  const out = {};
  const sel = String(getSelection() || '').trim();
  if (sel) out.selection = sel.slice(0, 4000);
  const h = location.hostname, p = location.pathname;
  const txt = el => (el && el.textContent || '').trim();
  if (/(^|\.)youtube\.com$/.test(h) && h !== 'music.youtube.com') {
    if (p === '/watch') {
      out.video = txt(document.querySelector('ytd-watch-metadata h1 yt-formatted-string, ytd-watch-metadata h1'))
        || document.title.replace(/^\(\d+\)\s*/, '').replace(/ - YouTube$/, '');
      const ch = document.querySelector('ytd-watch-metadata ytd-channel-name a, #owner ytd-channel-name a');
      if (ch) { out.channel = txt(ch); out.channel_url = ch.href; }
    } else if (p.startsWith('/shorts/')) {
      const ch = document.querySelector('ytd-reel-video-renderer[is-active] a[href^="/@"]');
      if (ch) { out.channel = txt(ch).replace(/^@/, ''); out.channel_url = ch.href; }
    } else if (/^\/(@|channel\/|c\/|user\/)/.test(p)) {
      const og = document.querySelector('meta[property="og:title"]');
      out.channel = txt(document.querySelector('yt-page-header-view-model h1, #channel-name #text'))
        || (og && og.content) || document.title.replace(/ - YouTube$/, '');
      out.channel_url = location.origin + '/' + p.split('/').filter(Boolean).slice(0, p.startsWith('/@') ? 1 : 2).join('/');
    }
  }
  if (withText) {
    const desc = document.querySelector('ytd-watch-metadata #description-inline-expander, ytd-text-inline-expander');
    const root = document.querySelector('article') || document.querySelector('main') || document.body;
    out.text = (desc ? 'Video description: ' + desc.innerText : root.innerText || '')
      .replace(/\n{3,}/g, '\n\n').slice(0, 12000);
  }
  return out;
}

async function tabInfo(withText) {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab) return {};
  const out = { url: tab.url || '', title: tab.title || '' };
  if (/^https?:/.test(out.url)) {
    try { Object.assign(out, await inTab(tab.id, pageInfo, [!!withText]) || {}); }
    catch (e) { out.error = String(e.message || e); }
  }
  return out;
}

// YouTube Music
let plCache = { at: 0, list: [] };

function scrapePlaylists() {
  const out = [], seen = new Set();
  document.querySelectorAll('a[href*="list="], a[href*="browse/VL"]').forEach(a => {
    const m = a.href.match(/[?&]list=([\w-]{10,})/) || a.href.match(/browse\/VL([\w-]{10,})/);
    if (!m || seen.has(m[1]) || /^(LM|RD|OLAK5uy_)/.test(m[1])) return;
    const item = a.closest('ytmusic-two-row-item-renderer, ytmusic-responsive-list-item-renderer');
    let title = item ? ((item.querySelector('.title') || {}).textContent || '').trim() : '';
    if (!title) title = (a.getAttribute('title') || a.textContent || '').trim();
    if (!title) return;
    seen.add(m[1]);
    out.push({ title, id: m[1] });
  });
  return out;
}

async function tabLoaded(tabId, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const t = await chrome.tabs.get(tabId).catch(() => null);
    if (!t) throw new Error('The tab closed.');
    if (t.status === 'complete') return t;
    await wait(300);
  }
  return chrome.tabs.get(tabId);
}

async function ytmPlaylists(fresh) {
  if (!fresh && Date.now() - plCache.at < 10 * 60000 && plCache.list.length) return plCache.list;
  const tab = await chrome.tabs.create({ url: 'https://music.youtube.com/library/playlists', active: false });
  try {
    await tabLoaded(tab.id);
    let list = [], last = -1;
    for (let i = 0; i < 20; i++) {                  // wait until the tiles stop appearing
      await wait(600);
      list = await inTab(tab.id, scrapePlaylists) || [];
      if (list.length && list.length === last) break;
      last = list.length;
    }
    if (list.length) plCache = { at: Date.now(), list };
    return list;
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {});
  }
}

async function ytmTab() {
  const tabs = await chrome.tabs.query({ url: 'https://music.youtube.com/*' });
  return tabs.find(t => t.audible) || tabs.find(t => /watch/.test(t.url || '')) || tabs[0] || null;
}

function ytmControl(what) {
  const v = document.querySelector('video');
  const click = s => { const b = document.querySelector(s); if (b) { b.click(); return true; } return false; };
  if (what === 'pause') { if (v && !v.paused && !click('#play-pause-button')) v.pause(); }
  else if (what === 'play' || what === 'resume') { if (v && v.paused && !click('#play-pause-button')) v.play(); }
  else if (what === 'toggle') { click('#play-pause-button'); }
  else if (what === 'next') { click('ytmusic-player-bar .next-button'); }
  else if (what === 'previous' || what === 'back') { click('ytmusic-player-bar .previous-button'); }
  else if (what === 'like' || what === 'dislike') {
    const b = document.querySelector(`ytmusic-player-bar #button-shape-${what} button, ytmusic-player-bar [aria-label="${what === 'like' ? 'Like' : 'Dislike'}"]`);
    if (!b) throw new Error(`No ${what} button on the player.`);
    if (b.getAttribute('aria-pressed') !== 'true') b.click();
  }
  const t = document.querySelector('ytmusic-player-bar .title');
  const b = document.querySelector('ytmusic-player-bar .byline');
  return { title: (t && t.textContent || '').trim(), artist: ((b && b.textContent || '').split('•')[0] || '').trim(),
           paused: v ? v.paused : null };
}

async function ytmOpen(url) {
  let tab = await ytmTab();
  if (tab) tab = await chrome.tabs.update(tab.id, { url });
  else tab = await chrome.tabs.create({ url, active: false });
  await tabLoaded(tab.id);
  let now = {};
  for (let i = 0; i < 16; i++) {                    // if the browser didn't start it by itself, press Play
    await wait(700);
    now = await inTab(tab.id, ytmControl, ['play']).catch(() => ({})) || {};
    if (now.paused === false) break;
  }
  return now;
}


// ── video: any tab's video, by voice ───────────────────────────────────────────────────────────────────────
function videoCtl(op, value) {
  const vids = [...document.querySelectorAll('video')].filter(v => v.readyState > 0 || v.duration > 0);
  if (!vids.length) return null;
  const v = vids.find(x => !x.paused) ||
    vids.sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0];
  const rates = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3];
  const end = isFinite(v.duration) ? v.duration : 1e9;
  if (op === 'play') v.play();
  else if (op === 'pause') v.pause();
  else if (op === 'toggle') { if (v.paused) v.play(); else v.pause(); }
  else if (op === 'speed') {
    let r = v.playbackRate;
    if (value === 'up') r = rates.find(x => x > r + 0.01) || r;
    else if (value === 'down') r = [...rates].reverse().find(x => x < r - 0.01) || r;
    else if (value === 'normal') r = 1;
    else r = Math.min(16, Math.max(0.1, +value || 1));
    v.playbackRate = r;
  }
  else if (op === 'seek') v.currentTime = Math.max(0, Math.min(end, +value || 0));
  else if (op === 'skip') v.currentTime = Math.max(0, Math.min(end, v.currentTime + (+value || 0)));
  return { time: Math.round(v.currentTime), duration: isFinite(v.duration) ? Math.round(v.duration) : null,
           paused: v.paused, rate: v.playbackRate, title: document.title.replace(/^\(\d+\)\s*/, '') };
}

async function videoTab() {
  const [act] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  const cands = [act, ...(await chrome.tabs.query({ audible: true }))].filter(Boolean);
  for (const t of cands) {
    if (!/^https?:/.test(t.url || '')) continue;
    try { if (await inTab(t.id, videoCtl, ['info'])) return t; } catch (e) {}
  }
  return null;
}

async function ytTranscript() {                      // runs in the page itself (it needs YouTube's player)
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const pl = document.getElementById('movie_player');
  let pr = null;
  try { pr = pl && pl.getPlayerResponse && pl.getPlayerResponse(); } catch (e) {}
  pr = pr || window.ytInitialPlayerResponse || {};
  const vd = pr.videoDetails || {};
  const out = { title: vd.title || document.title.replace(/ - YouTube$/, ''), channel: vd.author || '',
                duration: +vd.lengthSeconds || null, chapters: [], lines: [], source: '' };
  const seen = new Set();
  document.querySelectorAll('ytd-macro-markers-list-item-renderer').forEach(m => {
    const t = ((m.querySelector('#time') || {}).textContent || '').trim();
    const h = ((m.querySelector('h4') || {}).textContent || '').trim();
    if (t && h && !seen.has(t)) { seen.add(t); out.chapters.push({ time: t, title: h }); }
  });
  const tracks = (((pr.captions || {}).playerCaptionsTracklistRenderer || {}).captionTracks) || [];
  const pick = tracks.find(t => /^en/.test(t.languageCode) && t.kind !== 'asr') ||
               tracks.find(t => /^en/.test(t.languageCode)) || tracks[0];
  if (pick && pick.baseUrl) {
    try {
      const j = await (await fetch(pick.baseUrl + '&fmt=json3')).json();
      for (const e of j.events || []) {
        const txt = (e.segs || []).map(x => x.utf8).join('').replace(/\s+/g, ' ').trim();
        if (txt) out.lines.push([Math.round((e.tStartMs || 0) / 1000), txt]);
      }
      if (out.lines.length) out.source = 'captions';
    } catch (e) {}
  }
  if (!out.lines.length) {                           // YouTube's own "Show transcript" panel
    let segs = document.querySelectorAll('ytd-transcript-segment-renderer');
    if (!segs.length) {
      const btn = document.querySelector('ytd-video-description-transcript-section-renderer button, ' +
                                         'button[aria-label="Show transcript"]');
      if (btn) {
        btn.click();
        for (let i = 0; i < 25 && !document.querySelectorAll('ytd-transcript-segment-renderer').length; i++) await sleep(400);
      }
      segs = document.querySelectorAll('ytd-transcript-segment-renderer');
    }
    segs.forEach(sg => {
      const ts = ((sg.querySelector('.segment-timestamp') || {}).textContent || '').trim();
      const tx = ((sg.querySelector('.segment-text') || {}).textContent || '').trim();
      const sec = ts.split(':').map(Number).reduce((a, b) => a * 60 + b, 0);
      if (tx) out.lines.push([sec, tx]);
    });
    if (out.lines.length) out.source = 'panel';
  }
  return out;
}

async function ytWatchTab() {
  const isWatch = t => /^https:\/\/(www|m)\.youtube\.com\/watch/.test(t.url || '');
  const [act] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (act && isWatch(act)) return act;
  const all = (await chrome.tabs.query({ url: 'https://www.youtube.com/watch*' }));
  return all.find(t => t.audible) || all[0] || null;
}

// ── watching pages: price, changes, going live (fetched quietly; a hidden tab only if the page needs it) ───────
function htmlText(html) {
  return html.replace(/<(script|style|noscript|svg)[\s\S]*?<\/\1>/gi, ' ').replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&#39;|&apos;/g, "'").replace(/&quot;/g, '"').replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n').trim();
}

function priceFrom(html) {
  const num = x => { const m = String(x == null ? '' : x).replace(/,/g, '').match(/(\d+(?:\.\d{1,2})?)/); return m ? parseFloat(m[1]) : null; };
  const walk = o => {
    if (!o || typeof o !== 'object') return null;
    if (Array.isArray(o)) { for (const x of o) { const r = walk(x); if (r) return r; } return null; }
    if (o.offers) {
      for (const of of [].concat(o.offers)) {
        const p = num(of && (of.price != null ? of.price : of.lowPrice));
        if (p) return { price: p, currency: of.priceCurrency || '' };
      }
    }
    for (const k in o) if (o[k] && typeof o[k] === 'object') { const r = walk(o[k]); if (r) return r; }
    return null;
  };
  for (const m of html.matchAll(/<script[^>]*application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi)) {
    try { const r = walk(JSON.parse(m[1].trim())); if (r) return r; } catch (e) {}
  }
  const meta = html.match(/<meta[^>]+(?:property|itemprop)=["'](?:product:price:amount|og:price:amount|price)["'][^>]*content=["']([^"']+)["']/i)
            || html.match(/<meta[^>]+content=["']([^"']+)["'][^>]*(?:property|itemprop)=["'](?:product:price:amount|og:price:amount|price)["']/i);
  if (meta && num(meta[1])) return { price: num(meta[1]), currency: '' };
  for (const re of [/class="a-offscreen">\s*[^\d<]{0,4}([\d,]+\.\d{2})/, /class="discount_final_price[^"]*">\s*[^\d<]{0,4}([\d,]+[.,]\d{2})/,
                    /class="game_purchase_price[^"]*"[^>]*>\s*[^\d<]{0,4}([\d,]+[.,]\d{2})/, /itemprop="price"[^>]*>\s*[^\d<]{0,4}([\d,]+\.\d{2})/]) {
    const m = html.match(re);
    if (m && num(m[1])) return { price: num(m[1]), currency: '' };
  }
  return null;
}

function pageProbe() {                                  // the same, on a page that only fills in with JavaScript
  return { html: document.documentElement.outerHTML.slice(0, 3000000), text: (document.body || {}).innerText || '' };
}

async function probe(url, kind) {
  let html = '', text = '', title = '';
  try {
    const r = await fetch(url, { credentials: 'include', cache: 'no-store' });
    html = await r.text();
  } catch (e) {}
  const live = h => /"isLiveBroadcast"\s*:\s*true|"isLiveNow"\s*:\s*true/.test(h);
  let price = html ? priceFrom(html) : null;
  if (kind === 'price' && !price) {                   // not in the page's HTML: let it load in a hidden tab
    const tab = await chrome.tabs.create({ url, active: false });
    try {
      await tabLoaded(tab.id);
      await wait(3000);
      const p = await inTab(tab.id, pageProbe);
      html = p.html; text = p.text;
      price = priceFrom(html);
    } finally { chrome.tabs.remove(tab.id).catch(() => {}); }
  }
  const tm = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  title = tm ? htmlText(tm[1]) : '';
  return { title, price, live: live(html), text: (text || htmlText(html)).slice(0, 30000) };
}

// ── time on sites (counted here; Jarvis only nudges if they turned that on) ─────────────────────────────────
let lastTick = Date.now();
async function tick() {
  const now = Date.now(), dt = Math.min(60, (now - lastTick) / 1000);
  lastTick = now;
  try {
    const st = await chrome.idle.queryState(120);
    const w = await chrome.windows.getLastFocused({ populate: true });
    if (st !== 'active' || !w || !w.focused) return;
    const tab = (w.tabs || []).find(t => t.active);
    if (!tab || !/^https?:/.test(tab.url || '')) return;
    const site = new URL(tab.url).hostname.replace(/^www\./, '');
    const day = new Date(now - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const { usage = {} } = await chrome.storage.local.get('usage');
    usage[day] = usage[day] || {};
    usage[day][site] = Math.round((usage[day][site] || 0) + dt);
    for (const d of Object.keys(usage).sort().slice(0, -7)) delete usage[d];
    await chrome.storage.local.set({ usage });
    if (state.connected) send({ type: 'event', kind: 'usage', data: { day, totals: usage[day] } });
  } catch (e) {}
}
setInterval(tick, 20000);
chrome.alarms.onAlarm.addListener(() => tick());

async function run(cmd, a) {
  switch (cmd) {
    case 'tab_info': return tabInfo(a.text);
    case 'tabs': return (await chrome.tabs.query({})).map(t => ({ id: t.id, title: t.title || '', url: t.url || '',
                                                                   active: t.active, audible: !!t.audible }));
    case 'close_tabs': await chrome.tabs.remove(a.ids || []); return true;
    case 'focus_tab': {
      const t = await chrome.tabs.update(a.id, { active: true });
      await chrome.windows.update(t.windowId, { focused: true });
      return true;
    }
    case 'set_option': await chrome.storage.local.set({ learn_comments: !!a.learn_comments }); return true;
    case 'ytm_playlists': return ytmPlaylists(a.fresh);
    case 'ytm_play': return ytmOpen(a.url || `https://music.youtube.com/watch?list=${encodeURIComponent(a.id)}`);
    case 'ytm_control': {
      const tab = await ytmTab();
      if (!tab) throw new Error("YouTube Music isn't open in the browser.");
      return inTab(tab.id, ytmControl, [a.what || 'now']);
    }
    case 'video': {
      const t = await videoTab();
      if (!t) throw new Error("There's no video playing or open in your browser right now.");
      return inTab(t.id, videoCtl, [a.op || 'info', a.value == null ? null : a.value]);
    }
    case 'yt_transcript': {
      const t = await ytWatchTab();
      if (!t) throw new Error("There's no YouTube video open in your browser.");
      return inTab(t.id, ytTranscript, [], 'MAIN');
    }
    case 'probe': return probe(a.url, a.kind);
    case 'close_old': {
      const since = a.since_ms || 0;
      const old = (await chrome.tabs.query({})).filter(t => !t.pinned && !t.active && !t.audible &&
        t.lastAccessed && t.lastAccessed < since && /^https?:/.test(t.url || ''));
      if (old.length) await chrome.tabs.remove(old.map(t => t.id));
      return old.map(t => t.title || t.url);
    }
    case 'usage': return (await chrome.storage.local.get('usage')).usage || {};
    default: throw new Error('Unknown request: ' + cmd);
  }
}

// ── things the extension tells Jarvis ───────────────────────────────────────────────────────────────────────
chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (m.type === 'comment') {
    chrome.storage.local.get(['learn_comments', 'comments_seen']).then(o => {
      if (o.learn_comments === false) return;
      const data = { ...m.data, url: (sender.tab && sender.tab.url) || m.data.url };
      chrome.storage.local.set({ comments_seen: (o.comments_seen || 0) + 1, last_comment: data.text.slice(0, 140) });
      pushEvent('comment', data);
    });
  } else if (m.type === 'status') {
    loadCfg().then(() => connect()).then(() => reply({ ...state }));
    return true;
  }
});

// they deleted history: Jarvis forgets it too
chrome.history.onVisitRemoved.addListener(r => {
  pushEvent('history_removed', { all: !!r.allHistory, urls: (r.urls || []).slice(0, 3000) });
});
