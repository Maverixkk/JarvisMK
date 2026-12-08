const $ = id => document.getElementById(id);

function show(st) {
  const head = $('head');
  head.className = st.connected ? 'on' : (st.denied || st.noKey) ? 'bad' : '';
  $('state').textContent = st.connected ? 'Connected'
    : st.noKey ? 'Waiting for Jarvis to start'
    : st.denied ? "Key doesn't match. Restart Jarvis"
    : "Jarvis isn't running";
}

async function refresh() {
  const o = await chrome.storage.local.get(['learn_comments', 'comments_seen', 'last_comment']);
  const on = o.learn_comments !== false;
  $('learn').textContent = on ? 'On' : 'Off';
  $('learn').className = on ? '' : 'off';
  const n = o.comments_seen || 0;
  $('seen').textContent = n ? `${n} comment${n === 1 ? '' : 's'} seen` : 'No comments yet';
  $('last').textContent = n && o.last_comment ? `Last: ${o.last_comment}` : '';
}

$('learn').addEventListener('click', async () => {
  const { learn_comments } = await chrome.storage.local.get('learn_comments');
  await chrome.storage.local.set({ learn_comments: learn_comments === false });
  refresh();
});

chrome.runtime.sendMessage({ type: 'status' }).then(show).catch(() => show({}));
refresh();
