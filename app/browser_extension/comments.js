// Notices comments you post (YouTube, Reddit, X) and hands them to Jarvis so he gets to know you.
// Never DMs or chats; nothing from search boxes or password fields (only comment boxes).
(() => {
  const host = location.hostname;
  const site = /youtube/.test(host) ? 'YouTube' : /reddit/.test(host) ? 'Reddit' : 'X';
  const typed = new WeakMap();
  let lastSent = '';
  const editorOf = el => el && el.closest ? el.closest('[contenteditable="true"], [contenteditable=""], textarea') : null;
  const textOf = el => (el.tagName === 'TEXTAREA' ? el.value : el.innerText || '').trim();
  const privatePage = () => /\/messages|\/i\/chat|\/chat(\/|$)/.test(location.pathname);

  document.addEventListener('input', e => { const ed = editorOf(e.target); if (ed) typed.set(ed, textOf(ed)); }, true);

  function isSubmit(btn) {
    if (!btn) return false;
    if (btn.closest('#submit-button')) return true;                                     // YouTube
    if (/^tweetButton(Inline)?$/.test(btn.getAttribute('data-testid') || '')) return true; // X
    const label = ((btn.getAttribute('aria-label') || '') + ' ' + (btn.textContent || '')).trim().toLowerCase();
    return /^(comment|reply|post|save|tweet)\b/.test(label);
  }

  function nearbyEditor(btn) {
    let n = btn;
    for (let i = 0; i < 8 && n; i++) {
      n = n.parentElement;
      if (!n) break;
      for (const ed of n.querySelectorAll('[contenteditable="true"], textarea')) {
        const t = typed.get(ed) || textOf(ed);
        if (t) return { ed, t };
      }
    }
    return null;
  }

  function context(ed) {
    const c = { site, url: location.href, at: Date.now() / 1000,
                page: document.title.replace(/^\(\d+\)\s*/, '').replace(/\s+[-–|:]\s+(YouTube|Reddit|X)$/i, '').slice(0, 200) };
    if (site === 'YouTube') {
      const ch = document.querySelector('ytd-watch-metadata ytd-channel-name a');
      if (ch) c.channel = ch.textContent.trim();
      const thread = ed.closest('ytd-comment-thread-renderer');
      if (thread && ed.closest('ytd-comment-replies-renderer, #replies, ytd-comment-view-model, ytd-comment-renderer')) {
        const parent = thread.querySelector('#content-text');
        if (parent) c.replying_to = parent.textContent.trim().slice(0, 300);
      }
    }
    return c;
  }

  function send(t, ed) {
    if (privatePage() || !t || t === lastSent) return;
    lastSent = t;
    setTimeout(() => { if (lastSent === t) lastSent = ''; }, 30000);
    try {
      chrome.runtime.sendMessage({ type: 'comment', data: Object.assign(context(ed), { text: t.slice(0, 2000) }) })
        .catch(() => {});
    } catch (e) { /* the extension was reloaded: this page needs a refresh */ }
  }

  document.addEventListener('click', e => {
    const btn = e.target.closest && e.target.closest('button, [role="button"], #submit-button');
    if (!isSubmit(btn)) return;
    const f = nearbyEditor(btn);
    if (f) send(f.t, f.ed);
  }, true);

  document.addEventListener('keydown', e => {                    // Ctrl+Enter posts on X and Reddit
    if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey)) return;
    const ed = editorOf(e.target);
    if (ed) { const t = typed.get(ed) || textOf(ed); if (t) send(t, ed); }
  }, true);
})();
