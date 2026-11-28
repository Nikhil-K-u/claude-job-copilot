// Isolated-world bridge between the page (collect.js, MAIN world) and the service worker.
// It does nothing until the page dispatches 'pd-install' (done from Claude in Chrome's
// javascript_tool), so ordinary browsing is untouched and no globals are added to pages.
const send = (msg, cb) => {
  try { chrome.runtime.sendMessage(msg, r => cb(chrome.runtime.lastError ? null : r, chrome.runtime.lastError?.message)); }
  catch (e) { cb(null, e.message); }  // "Extension context invalidated" after an extension reload
};
document.addEventListener('pd-install', () => {
  send({ kind: 'install' }, (r, err) => document.dispatchEvent(new CustomEvent('pd-installed', { detail: r || 'err ' + err })));
});
window.addEventListener('message', ev => {
  if (ev.source !== window || ev.data?.kind !== 'pd-req') return;
  send({ kind: 'digest', path: ev.data.path, payload: ev.data.payload }, (out, err) => {
    window.postMessage({ kind: 'pd-res', id: ev.data.id, out: out ?? JSON.stringify({ error: 'bridge: ' + (err || 'no response') }) }, '*');
  });
});
