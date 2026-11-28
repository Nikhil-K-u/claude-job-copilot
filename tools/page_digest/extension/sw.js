// Service worker: injects collect.js on request and forwards digests to the local server.
// An extension's own requests aren't bound by the page's CSP, which is the whole point:
// LinkedIn-style connect-src rules and Chrome's local-network prompt both block page fetches.
const SERVER = 'http://127.0.0.1:8765';

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.kind === 'install' && sender.tab) {
    const target = { tabId: sender.tab.id, frameIds: [sender.frameId] };
    (async () => {
      await chrome.scripting.executeScript({ target, world: 'MAIN', func: () => { window.__pdBridge = true; } });
      await chrome.scripting.executeScript({ target, world: 'MAIN', files: ['collect.js'] });
      sendResponse('ok');
    })().catch(e => sendResponse('err ' + e.message));
    return true;
  }
  if (msg.kind === 'digest') {
    const targetPath = msg.path?.startsWith('/') ? msg.path : (msg.path === 'autofill' ? '/autofill' : '/digest');
    // The server fills passwords only on the tab that asked, so tell it which one (sender is set by Chrome).
    const pageOrigin = sender.origin || (sender.url ? new URL(sender.url).origin : '');
    fetch(SERVER + targetPath, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-PD-Page-Origin': pageOrigin }, body: JSON.stringify(msg.payload) })
      .then(r => r.text()).then(sendResponse)
      .catch(e => sendResponse(JSON.stringify({ error: 'digest server unreachable (start tools/page_digest/server.py): ' + e.message })));
    return true;
  }
});
