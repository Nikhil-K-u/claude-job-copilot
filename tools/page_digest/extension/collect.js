// Page digest collector (MAIN world). Defines window.__digest(goal) and window.__act(cid, action, value).
// Installed by the Page Digest Bridge extension when the page dispatches 'pd-install'; it can also be
// pasted through Claude in Chrome's javascript_tool on a browser without the extension.
// __digest tags every visible interactive element with data-cid, sends the page to the local digest
// server (tools/page_digest/server.py) and resolves to the small JSON digest.
(() => {
  if (window.__digest) return 'digest already installed';
  const SERVER = 'http://127.0.0.1:8765';
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return (r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none') || el.type === 'file'; };
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const labelOf = el => {
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) return l.innerText; }
    const lab = el.closest('label'); if (lab) return lab.innerText;
    const by = el.getAttribute('aria-labelledby');
    if (by) return by.split(/\s+/).map(i => document.getElementById(i)?.innerText || '').join(' ');
    const fs = el.closest('fieldset'); if (fs && fs.querySelector('legend')) return fs.querySelector('legend').innerText + ' :: ' + (el.value || '');
    return el.innerText || el.placeholder || el.name || el.title || '';
  };
  const dialog = () => [...document.querySelectorAll('[role=dialog], dialog[open], .jobs-easy-apply-modal')].filter(vis).pop();
  let next = 1;
  const collect = () => {
    const dlg = dialog();
    // Native controls plus the ARIA widgets that custom form kits (Workday, react-select, PrimeNG) use.
    const sel = 'input, select, textarea, button, a[href], [role=button], [role=radio], [role=checkbox], [role=combobox], ' +
                '[role=switch], [role=option], [contenteditable=true]';
    const els = [];
    for (const el of document.querySelectorAll(sel)) {
      if (!vis(el) || el.type === 'hidden') continue;
      if (!el.dataset.cid) el.dataset.cid = String(next++);
      const tag = el.tagName.toLowerCase();
      const role = el.getAttribute('role') || '';
      const e = { cid: el.dataset.cid, tag: role === 'option' ? 'option' : tag, type: el.type || role, label: clean(labelOf(el)).slice(0, 200) };
      if (tag === 'select') { e.options = [...el.options].map(o => clean(o.text)); e.value = clean(el.selectedOptions[0]?.text); }
      else if (el.getAttribute('aria-haspopup') === 'listbox') { e.type = 'dropdown'; e.value = clean(el.innerText).slice(0, 100); }
      else if ('value' in el && tag !== 'button') e.value = el.type === 'password' ? '' : clean(el.value).slice(0, 100);
      if (el.checked || el.getAttribute('aria-checked') === 'true' || el.getAttribute('aria-selected') === 'true') e.checked = true;
      if (el.required || el.getAttribute('aria-required') === 'true') e.required = true;
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') e.disabled = true;
      if (el.getAttribute('aria-invalid') === 'true') e.invalid = true;
      if (dlg && dlg.contains(el)) e.inDialog = true;
      if (tag === 'a' && !e.inDialog && !e.label) continue;
      els.push(e);
    }
    const dialogText = dlg ? clean(dlg.innerText) : '';
    return { url: location.origin + location.pathname, title: document.title, elements: els, dialogText,
             text: (dialogText ? 'DIALOG: ' + dialogText + '\n\nPAGE: ' : '') + clean(document.body.innerText) };
  };

  // Transport 1: the Page Digest Bridge extension (works on every site: no CSP, no local-network prompt).
  const viaBridge = payload => new Promise((resolve, reject) => {
    const id = Math.random().toString(36).slice(2);
    const onMsg = ev => {
      if (ev.source !== window || ev.data?.kind !== 'pd-res' || ev.data.id !== id) return;
      removeEventListener('message', onMsg); resolve(ev.data.out);
    };
    addEventListener('message', onMsg);
    setTimeout(() => { removeEventListener('message', onMsg); reject(new Error('bridge timeout')); }, 120000);
    window.postMessage({ kind: 'pd-req', id, payload }, '*');
  });
  // Transport 3: relay popup served by the digest server; window.open and postMessage aren't governed
  // by connect-src. Needs a pop-up exception or a real click (see __relayButton).
  let relay = null;
  const viaRelay = payload => new Promise((resolve, reject) => {
    const id = Math.random().toString(36).slice(2);
    const send = () => relay.postMessage({ kind: 'digest-req', id, payload }, SERVER);
    const onMsg = ev => {
      if (ev.origin !== SERVER) return;
      if (ev.data?.kind === 'digest-ready') send();
      if (ev.data?.kind === 'digest-res' && ev.data.id === id) { removeEventListener('message', onMsg); resolve(ev.data.out); }
    };
    addEventListener('message', onMsg);
    setTimeout(() => { removeEventListener('message', onMsg); reject(new Error('relay timeout')); }, 120000);
    if (!relay || relay.closed) relay = window.open(SERVER + '/relay', 'digest_relay', 'popup,width=320,height=120');
    else send();
    if (!relay) reject(new Error('popup blocked'));
  });
  window.__relayButton = () => {
    const b = document.createElement('button');
    b.textContent = 'relay';
    b.style.cssText = 'position:fixed;left:0;top:0;width:60px;height:60px;z-index:2147483647;background:#0a0;color:#fff;font:12px sans-serif;border:0';
    b.onclick = () => { relay = window.open(SERVER + '/relay', 'digest_relay', 'popup,width=320,height=120'); b.remove(); };
    document.body.appendChild(b);
    return 'relay button at 0,0 (60x60)';
  };
  window.__digest = async (goal, opts = {}) => {
    const payload = { ...collect(), goal, raw: !!opts.raw };
    if (window.__pdBridge) {
      try { return await viaBridge(payload); } catch (e) { /* extension reloaded or missing: fall through */ }
    }
    try {
      // Transport 2: direct fetch. Chrome's local-network check can make this hang rather than fail: probe first.
      const h = await fetch(SERVER + '/health', { signal: AbortSignal.timeout(1500) });
      if (!h.ok) throw new Error('health ' + h.status);
      const r = await fetch(SERVER + '/digest', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      return JSON.stringify(await r.json());
    } catch (e) { return await viaRelay(payload); }
  };

  // Act on a cid without screenshots. Actions:
  //   click                      el.click()
  //   press                      full pointer/mouse sequence, for custom widgets that ignore click()
  //   set   (value)              native value setter + input/change/blur (plain and most React inputs)
  //   type  (value)              focus, select all, insertText: what a keyboard does, for stubborn inputs
  //   select (option label)      native <select>
  //   check (true/false)         checkbox / radio
  //   pick  (option text)        visible [role=option] or <li> with that exact text (cid is ignored)
  //   pt                         scroll into view and return the element's centre [x, y, innerWidth, innerHeight]
  //                              for a real click with the computer tool
  const press = el => { for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'])
    el.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window })); };
  window.__act = (cid, action = 'click', value) => {
    if (action === 'pick') {
      const want = clean(value).toLowerCase();
      const o = [...document.querySelectorAll('[role=option], [role=listbox] li, ul[role=menu] li, lyte-drop-item')].filter(vis)
        .find(o => clean(o.innerText).toLowerCase() === want);
      if (!o) return 'option not found: ' + [...document.querySelectorAll('[role=option]')].filter(vis).map(o => clean(o.innerText)).slice(0, 15).join(' | ');
      o.scrollIntoView({ block: 'center', behavior: 'instant' }); press(o);
      return 'picked ' + clean(o.innerText);
    }
    const el = byCid(cid);
    if (!el) return `cid ${cid} not found`;
    el.scrollIntoView({ block: 'center', behavior: 'instant' });
    if (action === 'pt') { const r = el.getBoundingClientRect();
      return JSON.stringify([Math.round(r.left + Math.min(r.width / 2, 150)), Math.round(r.top + r.height / 2), innerWidth, innerHeight]); }
    if (action === 'click') { el.click(); return 'clicked ' + cid; }
    if (action === 'press') { press(el); return 'pressed ' + cid; }
    if (action === 'check') { if (!!el.checked !== !!value) el.click(); return `checked=${el.checked}`; }
    if (action === 'type') {
      el.focus(); if (el.select) el.select(); else document.execCommand('selectAll');
      document.execCommand('insertText', false, String(value));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      return `typed ${cid}=${clean('value' in el ? el.value : el.innerText).slice(0, 80)}`;
    }
    if (action === 'set' || action === 'select') {
      const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      let v = value;
      if (action === 'select') { const o = [...el.options].find(o => clean(o.text) === clean(value)); if (!o) return 'option not found'; v = o.value; }
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      el.dispatchEvent(new Event('blur', { bubbles: true }));
      return `set ${cid}=${clean(el.tagName === 'SELECT' ? el.selectedOptions[0]?.text : el.value)}`;
    }
    return 'unknown action';
  };
  // Apply the "answers" list from __digest('ANSWERS') in one call. Returns [cid, result] pairs to review.
  window.__fill = async (answers) => {
    const out = [];
    for (const a of answers || []) {
      const v = a.value === 'true' ? true : a.value === 'false' ? false : a.value;
      const action = a.do === 'check' ? 'check' : a.do === 'select' ? 'select' : a.do === 'pick' ? 'pick' : 'type';
      let r = window.__act(a.do === 'pick' ? 0 : a.cid, action, v);
      if (action === 'type' && !String(r).endsWith('=' + String(v).slice(0, 80))) r = window.__act(a.cid, 'set', v);
      out.push([a.cid, String(r).slice(0, 60)]);
      await new Promise(res => setTimeout(res, 300));
    }
    return JSON.stringify(out);
  };
  // ------------------------------------------------------------------ __autofill (2026-10-05)
  // One call fills a whole form step: collect every field (dialog first, same-origin iframes too),
  // POST the field list to /autofill (identity fields answered locally by the server, the rest in ONE
  // Gemini call), apply the plan here without sleeps (hidden windows throttle timers), re-check, and
  // return a compact report. It never presses Next/Submit and never echoes field values.
  //   await __autofill({source: 'LinkedIn', expected: '<expected CTC>'})   // apply
  //   await __autofill({dry: true})                                  // plan only
  const docs = () => {
    const out = [document];
    for (const f of document.querySelectorAll('iframe')) {
      try { if (f.contentDocument?.body && vis(f)) out.push(f.contentDocument); } catch (e) { /* cross-origin */ }
    }
    return out;
  };
  const byCid = cid => { for (const d of docs()) { const el = d.querySelector(`[data-cid="${cid}"]`); if (el) return el; } return null; };
  const yieldTask = () => new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0); });
  const fiberProps = el => {  // nearest React props holding options + onChange (react-select)
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      const k = Object.keys(n).find(k => k.startsWith('__reactFiber$'));
      for (let f = k && n[k]; f; f = f.return) {
        const p = f.memoizedProps;
        // react-select's own commonProps (selectOption + getValue) first: it runs the library's full
        // select pipeline. A wrapper's onChange often expects other arguments (Greenhouse threw on it).
        if (p && typeof p.selectOption === 'function' && Array.isArray(p.options)) return p;
        if (p && typeof p.onChange === 'function' && Array.isArray(p.options) && 'value' in p && !p.getValue) return p;
      }
      if (k) break;
    }
    return null;
  };
  const flatOpts = opts => opts.flatMap(o => Array.isArray(o?.options) ? o.options : [o]);
  const optLabel = o => clean(typeof o === 'string' ? o : (o?.label ?? o?.name ?? o?.value ?? ''));
  const qtext = el => {  // the question a control belongs to
    let t = '';
    if (el.getAttribute('aria-label')) t = el.getAttribute('aria-label');
    if (!t && el.id) { const l = el.ownerDocument.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = l.innerText; }
    if (!t) { const by = el.getAttribute('aria-labelledby');
      if (by) t = by.split(/\s+/).map(i => el.ownerDocument.getElementById(i)?.innerText || '').join(' '); }
    if (!t && el.type !== 'radio' && el.type !== 'checkbox') { const lab = el.closest('label'); if (lab) t = lab.innerText; }
    if (!t) { const fs = el.closest('fieldset'); if (fs?.querySelector('legend')) t = fs.querySelector('legend').innerText; }
    for (let n = el.parentElement, i = 0; !t && n && i < 5; n = n.parentElement, i++) {
      const c = [...n.querySelectorAll('label, legend, [class*="label" i], [class*="question" i], [class*="title" i]')]
        .find(x => !x.contains(el) && !x.querySelector('input, select, textarea') && clean(x.innerText) &&
                   (x.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
      if (c) t = c.innerText;
    }
    // MUI-style forms (TurboHire): question text in plain divs; take the nearest ancestor that
    // holds only this control and has text of its own.
    for (let n = el.parentElement, i = 0; !t && n && i < 8; n = n.parentElement, i++) {
      if ([...n.querySelectorAll('input:not([type=hidden]), select, textarea')].some(x => x !== el && !(el.name && x.name === el.name))) break;
      const txt = clean(n.innerText); if (txt && txt.length < 300) t = txt;
    }
    // Generic part labels (iCIMS "Month / Day / Year") swap start and end dates unless the group
    // heading comes with them: prefix the first line of the nearest ancestor that adds text.
    if (/^(month|day|date|year|mm|dd|yyyy|from|to)\W*$/i.test(clean(t))) {
      for (let n = el.parentElement, i = 0; n && i < 5; n = n.parentElement, i++) {
        const head = clean((n.innerText || '').split('\n').find(x => clean(x)) || '');
        if (head && !/^(month|day|date|year|mm|dd|yyyy|from|to)\W*$/i.test(head)) { t = head + ' - ' + clean(t); break; }
      }
    }
    return clean(t || el.placeholder || el.name || el.title || '').replace(/\s*\*$/, '').slice(0, 300);
  };
  const optText = el => { const l = el.id && el.ownerDocument.querySelector(`label[for="${CSS.escape(el.id)}"]`);
    return clean(l?.innerText || el.closest('label')?.innerText || el.getAttribute('aria-label') || el.value); };
  const tag = el => { if (!el.dataset.cid) el.dataset.cid = String(next++); return el.dataset.cid; };
  const SKIP_TYPES = /^(hidden|submit|button|image|reset|search)$/;

  const fields = () => {
    const out = [], groups = {}, seenRs = new Set();
    for (const d of docs()) {
      const dlg = d === document ? dialog() : null;
      const root = dlg || d;
      for (const el of root.querySelectorAll('input, select, textarea, [role=combobox], button[aria-haspopup=listbox], lyte-drop-button')) {
        const type = (el.type || '').toLowerCase();
        if (SKIP_TYPES.test(type) || el.disabled || el.readOnly && type !== 'file' && !el.getAttribute('role')) continue;
        if (!vis(el) && type !== 'file' && type !== 'radio' && type !== 'checkbox') continue;
        if ((type === 'radio' || type === 'checkbox') && !vis(el) && !vis(el.closest('label') || el.parentElement)) continue;
        const req = el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(qtext(el) + (el.closest('label')?.innerText || ''));
        if (type === 'radio' || type === 'checkbox') {
          const gk = (el.name || '') + '|' + (el.closest('fieldset, [role=radiogroup], [role=group]')?.dataset.cid || tag(el.closest('fieldset, [role=radiogroup], [role=group]') || el));
          const same = el.name ? root.querySelectorAll(`input[name="${CSS.escape(el.name)}"]`).length : 1;
          if (type === 'checkbox' && same < 2) {
            out.push({ cid: tag(el), kind: 'checkbox', label: (optText(el) + ' ' + (optText(el) === qtext(el) ? '' : qtext(el))).trim().slice(0, 300),
                       name: el.name, filled: el.checked, required: req });
            continue;
          }
          if (!groups[gk]) { groups[gk] = { cid: tag(el), kind: type === 'radio' ? 'radio' : 'checks', label: '', options: [], els: [], required: req, name: el.name };
            out.push(groups[gk]); }
          const g = groups[gk]; g.options.push(optText(el)); g.els.push(tag(el)); if (el.checked) g.filled = true;
          if (!g.label) { const fs = el.closest('fieldset, [role=radiogroup], [role=group]');
            g.label = clean(fs?.querySelector('legend')?.innerText || (fs?.getAttribute('aria-labelledby') && d.getElementById(fs.getAttribute('aria-labelledby'))?.innerText) || '');
            if (!g.label) { // text just before the first option
              for (let n = el.closest('label') || el, i = 0; !g.label && n && i < 6; n = n.parentElement, i++) {
                const prev = n.previousElementSibling; if (prev && clean(prev.innerText) && !prev.querySelector('input')) g.label = clean(prev.innerText).slice(0, 300);
              } } }
          continue;
        }
        const f = { cid: tag(el), label: qtext(el), name: el.name || '', fid: el.id || '', ac: el.getAttribute('autocomplete') || '', required: req };
        if (el.getAttribute('aria-invalid') === 'true') f.invalid = true;
        if (type === 'file') { f.kind = 'file'; out.push(f); continue; }
        if (el.tagName === 'SELECT') { f.kind = 'select'; f.options = [...el.options].map(o => clean(o.text)).filter(Boolean);
          f.filled = el.selectedIndex > 0 && !/^(select|choose|please|--)/i.test(clean(el.selectedOptions[0]?.text)); out.push(f); continue; }
        // MUI v4 Autocomplete puts role=combobox on a wrapper div around the real input: keep the input only.
        if (el.tagName !== 'INPUT' && el.tagName !== 'BUTTON' && el.querySelector('input:not([type=hidden])')) continue;
        const rs = fiberProps(el);
        if (rs) { const id = rs.selectOption || rs.onChange; if (seenRs.has(id)) continue; seenRs.add(id); }  // one react-select = one field
        if (rs || el.tagName === 'LYTE-DROP-BUTTON' || el.getAttribute('role') === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox' ||
            el.getAttribute('aria-autocomplete') === 'list' || el.closest('[role=combobox]')) {
          f.kind = 'combobox';
          if (rs) { f.options = flatOpts(rs.options).map(optLabel).filter(Boolean).slice(0, 300);
            const cur = rs.getValue ? rs.getValue() : rs.value; f.filled = Array.isArray(cur) ? cur.length > 0 : !!cur; f.rs = true; }
          else f.filled = el.tagName === 'BUTTON' || el.tagName === 'LYTE-DROP-BUTTON'
            ? !/^(select|choose|month|year|-*\s*none\s*-*$)/i.test(clean(el.innerText)) && !!clean(el.innerText) : !!el.value;
          out.push(f); continue;
        }
        f.kind = el.tagName === 'TEXTAREA' ? 'textarea' : (['number', 'date', 'email', 'tel', 'url', 'password'].includes(type) ? type : 'text');
        if (f.kind === 'tel') { const box = el.closest('div')?.parentElement; if (box?.querySelector('select, [class*="country" i], [class*="flag" i]')) f.cc_separate = true; }
        f.filled = !!clean(el.value);
        out.push(f);
      }
    }
    return out;
  };

  const setNative = (el, v) => {
    const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
    for (const t of ['input', 'change', 'blur']) el.dispatchEvent(new Event(t, { bubbles: true }));
  };
  const visibleOption = (d, want) => [...d.querySelectorAll('[role=option], [role=listbox] li, ul[role=menu] li, [role=menuitem], [role=gridcell], lyte-drop-item')]
    .filter(vis).find(o => clean(o.innerText).toLowerCase() === want || clean(o.innerText).toLowerCase().startsWith(want));
  const applyOne = async (f, v) => {
    const el = byCid(f.cid); if (!el) return 'gone';
    const d = el.ownerDocument;
    if (f.kind === 'select') { const o = [...el.options].find(o => clean(o.text) === clean(v)); if (!o) return 'no option';
      setNative(el, o.value); return el.value === o.value ? '' : 'did not stick'; }
    if (f.kind === 'radio' || f.kind === 'checks') {
      const want = (Array.isArray(v) ? v : [v]).map(x => clean(x));
      let hit = 0;
      for (const c of f.els) { const r = byCid(c); if (r && want.includes(optText(r)) && !r.checked) { r.click(); if (!r.checked) { r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); } }
        if (r?.checked && want.includes(optText(r))) hit++; }
      return hit ? '' : 'no option';
    }
    if (f.kind === 'checkbox') { const want = v === true || v === 'true';
      if (el.checked !== want) el.click(); if (el.checked !== want) { el.checked = want; el.dispatchEvent(new Event('change', { bubbles: true })); }
      return el.checked === want ? '' : 'did not stick'; }
    if (f.kind === 'combobox') {
      const rs = fiberProps(el);
      if (rs) { const o = flatOpts(rs.options).find(o => optLabel(o) === clean(v)); if (!o) return 'no option';
        if (rs.selectOption) rs.selectOption(o); else rs.onChange(rs.isMulti ? [o] : o, { action: 'select-option', option: o });
        await yieldTask(); await yieldTask(); return ''; }
      press(el); await yieldTask(); await yieldTask();
      if (el.tagName === 'INPUT' && !visibleOption(d, clean(v).toLowerCase())) { el.focus(); document.execCommand('insertText', false, String(v)); await yieldTask(); await yieldTask(); }
      const o = visibleOption(d, clean(v).toLowerCase());
      if (!o) { el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return 'widget: options not rendered'; }
      press(o); return '';
    }
    // text-like
    const s = String(v);
    setNative(el, s);
    if (clean(el.value) !== clean(s)) { el.focus(); if (el.select) el.select(); document.execCommand('insertText', false, s); el.dispatchEvent(new Event('change', { bubbles: true })); el.blur?.(); }
    return clean(el.value) === clean(s) ? '' : 'did not stick';
  };

  const post = (path, payload) => new Promise(async (resolve, reject) => {
    if (window.__pdBridge) {
      const id = Math.random().toString(36).slice(2);
      const onMsg = ev => { if (ev.source !== window || ev.data?.kind !== 'pd-res' || ev.data.id !== id) return;
        removeEventListener('message', onMsg); resolve(ev.data.out); };
      addEventListener('message', onMsg);
      setTimeout(() => { removeEventListener('message', onMsg); reject(new Error('bridge timeout')); }, 120000);
      return window.postMessage({ kind: 'pd-req', id, path, payload }, '*');
    }
    try { const r = await fetch(SERVER + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload), signal: AbortSignal.timeout(110000) });
      resolve(await r.text()); } catch (e) { reject(e); }
  });

  const report = () => {  // what still blocks the step: empty required fields + visible errors (labels only)
    const fs = fields();
    const empty = fs.filter(f => f.required && !f.filled && f.kind !== 'file').map(f => `${f.cid}:${f.label.slice(0, 60)}`);
    const files = fs.filter(f => f.kind === 'file').map(f => `${f.cid}:${f.label.slice(0, 40)}`);
    const errs = [];
    for (const d of docs()) for (const e of d.querySelectorAll('[role=alert], [class*="error" i]:not(input), [class*="invalid-feedback" i]'))
      if (vis(e) && clean(e.innerText) && clean(e.innerText).length < 160 && !errs.includes(clean(e.innerText))) errs.push(clean(e.innerText));
    return { empty_required: empty.slice(0, 20), files, errors: errs.slice(0, 8) };
  };
  window.__formStatus = () => JSON.stringify(report());

  // The Gemini call can outlast one evaluate call (CDP gives up at 45 s), so the job runs in the
  // background: __autofill waits up to opts.wait seconds (default 30) and otherwise returns
  // {pending:true}; then call `await __autofill.result()` (waits another 30 s) until it is done.
  let job = null;
  const waitJob = async secs => {
    const t = new Promise(r => setTimeout(() => r(JSON.stringify({ pending: true, hint: 'call: await __autofill.result()' })), secs * 1000));
    return Promise.race([job, t]);
  };
  window.__autofill = async (opts = {}) => { job = run(opts); return waitJob(opts.wait ?? 30); };
  window.__autofill.result = async (secs = 30) => job ? waitJob(secs) : JSON.stringify({ error: 'no autofill running' });
  // Open each option-less combobox once and read what it offers, so the LLM picks a real option.
  const harvest = async fs => {
    for (const f of fs) {
      if (f.kind !== 'combobox' || f.options?.length || f.filled) continue;
      const el = byCid(f.cid); if (!el) continue;
      press(el); el.focus?.(); await yieldTask(); await yieldTask();
      const d = el.ownerDocument;
      const opts = [...d.querySelectorAll('[role=option], [role=listbox] li, lyte-drop-item')].filter(vis).map(o => clean(o.innerText)).filter(Boolean);
      if (opts.length) f.options = [...new Set(opts)].slice(0, 300);  // country lists run to ~250
      el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); el.blur?.(); await yieldTask();
    }
  };

  const run = async (opts = {}) => {
    const fs = fields();
    if (!fs.length) return JSON.stringify({ error: 'no form fields found (open the form / dialog first)' });
    await harvest(fs);
    const slim = fs.map(({ els, ...f }) => ({ ...f, label: f.label }));
    const ctxText = clean((dialog() || document.body).innerText).slice(0, 4000);
    let res;
    try { res = JSON.parse(await post('/autofill', { _autofill: true, fields: slim, url: location.origin + location.pathname, title: document.title,
                                                       text: ctxText, source: opts.source || '', expected: opts.expected || '' })); }
    catch (e) { return JSON.stringify({ error: 'digest server unreachable - run: python3 tools/page_digest/ensure_server.py (' + String(e.message || e).slice(0, 60) + ')' }); }
    if (res.error) return JSON.stringify({ error: res.error });
    if (opts.dry) return JSON.stringify({ plan: res.plan.map(p => [p.cid, (fs.find(f => f.cid === p.cid)?.label || '').slice(0, 50), p.src ? '(profile)' : p.v]),
                                          ask: res.ask, left: res.left, llm: res.llm });
    const byId = Object.fromEntries(fs.map(f => [f.cid, f]));
    const failed = [], widgets = [];
    let filled = 0, rsDone = 0;
    for (const p of res.plan) {
      const f = byId[p.cid]; if (!f) continue;
      let r;
      try { r = await applyOne(f, p.v); } catch (e) { r = 'error ' + String(e.message).slice(0, 40); }
      if (!r) { filled++; if (f.rs) rsDone++; }
      else if (r.startsWith('widget')) widgets.push([f.cid, f.label.slice(0, 60), p.src ? '(profile:' + p.src + ')' : String(p.v).slice(0, 60)]);
      else failed.push([f.cid, f.label.slice(0, 60), r]);
    }
    await yieldTask();
    return JSON.stringify({ filled, failed, widgets, ask: res.ask, left: res.left, ...report(), llm: res.llm,
                            ...(res.suspicious ? { suspicious: res.suspicious } : {}) });
  };
  window.__supervisorLogin = async (opts = {}) => {
    const fs = fields();
    const elList = collect().elements;
    const ctxText = clean((dialog() || document.body).innerText).slice(0, 4000);
    const payload = {
      url: location.origin + location.pathname,
      title: document.title,
      text: ctxText,
      fields: fs.map(({ els, ...f }) => ({ ...f })),
      elements: elList,
      source: opts.source || '',
    };
    let res;
    try {
      const raw = await post('/supervisor/login', payload);
      res = JSON.parse(raw);
    } catch (e) {
      return JSON.stringify({ error: 'supervisor login request failed: ' + String(e.message || e).slice(0, 80) });
    }
    if (res.error) return JSON.stringify({ error: res.error });
    if (res.status !== 'ok') return JSON.stringify(res);  // missing_credentials or refused: the user logs in

    const plan = res.plan || [];
    const filled = [], failed = [];
    for (const p of plan) {
      const f = fs.find(x => x.cid === p.cid);
      let r = '';
      try { if (f) r = await applyOne(f, p.v); else window.__act(p.cid, 'set', p.v); } catch (e) { r = 'error ' + String(e.message).slice(0, 40); }
      if (r) failed.push([p.cid, r]); else filled.push(p.cid);
    }
    await yieldTask();
    // Submit only a complete fill, and say what really happened so a failed login isn't read as done.
    const submit = !!res.submit_cid && opts.auto_submit !== false && filled.length > 0 && !failed.length;
    if (submit) window.__act(res.submit_cid, 'click');
    return JSON.stringify({
      status: !filled.length ? 'nothing_filled' : failed.length ? 'partial' : submit ? 'filled_and_submitted' : 'filled_not_submitted',
      portal: res.portal,
      filled_count: filled.length,
      failed,
      submitted: submit
    });
  };

  return 'digest installed';
})();

