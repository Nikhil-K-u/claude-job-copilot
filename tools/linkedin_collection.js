// Read a logged-in LinkedIn job collection (Premium "top applicant" and others) page by page.
//
// Why (2026-10-06): the user has LinkedIn Premium. Its "Jobs where you're a top applicant" list
// (https://www.linkedin.com/jobs/collections/top-applicant/) is visible only when logged in, so the
// guest-API linkedin-search CLI never sees it. Paste this whole file into Claude in Chrome's
// javascript_tool on the collection page (CSP blocks loading it any other way). Read the results
// back, save them as `{"results": [...]}` in `<run>/li_top.json` and pool them with
// `--input "linkedin-search=<run>/li_*.json"`.
//
// Cards are virtualised (empty until scrolled into view), so each card is scrolled into view
// before it is read. Class names are hashed, so fields come from the card's text lines:
// [title, company, location, ...status lines]. The run stops after MAX_PAGES pages or when
// there is no Next button; call it again to carry on from the page it stopped on (one evaluate call
// is capped at about 45 s, roughly 6 pages). Results accumulate in window.__liCollection across
// calls. The Chrome tool cuts evaluate output at ~1,000 characters, so the last call (no Next
// button left) posts everything through the Page Digest Bridge to the local server, which writes
// job_scraper/inbox/li_top_applicant.json. Copy that into the run directory as li_top.json.
const MAX_PAGES = 6;
const COLLECTION = location.pathname.split('/').filter(Boolean)[2] || 'collection';  // e.g. top-applicant
const sleep = ms => new Promise(r => setTimeout(r, ms));
const results = (window.__liCollection ||= []);
let pages = 0, more = false;
for (let i = 0; i < 60 && !document.querySelector('li[data-occludable-job-id]'); i++) await sleep(250);  // fresh page load
if (!document.querySelector('li[data-occludable-job-id]')) throw new Error('no job cards: not logged in, window hidden, or LinkedIn changed its markup');
for (; pages < MAX_PAGES; pages++) {
  const lis = [...document.querySelectorAll('li[data-occludable-job-id]')];
  for (const li of lis) { li.scrollIntoView({block: 'center'}); await sleep(120); }
  await sleep(600);
  for (const li of lis) {
    const lines = li.innerText.split('\n').map(s => s.trim()).filter(Boolean).filter((s, i, a) => s !== a[i - 1]);
    if (lines.length < 2) continue;
    const id = li.dataset.occludableJobId;
    if (results.some(r => r.id === id)) continue;
    const t = li.querySelector('time');
    results.push({
      id, title: lines[0], company: lines[1], location: lines[2] || null,
      date: t ? t.getAttribute('datetime') : null,
      easyApply: lines.includes('Easy Apply'), viewed: lines.includes('Viewed'),
      url: `https://www.linkedin.com/jobs/view/${id}/`,
      source: 'linkedin-' + COLLECTION,  // survives pool_jobs.py into seen_jobs.json, so /rank can flag it
    });
  }
  const next = document.querySelector('button.jobs-search-pagination__button--next');
  more = !!next && !next.disabled;
  if (!more) { pages++; break; }
  const firstId = lis[0]?.dataset.occludableJobId;
  next.click();
  for (let i = 0; i < 50; i++) {  // wait for the list to swap to the next page
    await sleep(150);
    const f = document.querySelector('li[data-occludable-job-id]');
    if (f && f.dataset.occludableJobId !== firstId) break;
  }
  await sleep(500);
}
let saved = null;
if (!more) {  // whole collection read: hand it to the digest server (vet_url.py starts it)
  document.dispatchEvent(new Event('pd-install'));
  const id = Math.random().toString(36).slice(2);
  saved = await new Promise(res => {
    const h = ev => { if (ev.data?.kind === 'pd-res' && ev.data.id === id) { removeEventListener('message', h); res(ev.data.out); } };
    addEventListener('message', h);
    setTimeout(() => res('timeout: is the Page Digest Bridge extension loaded?'), 15000);
    postMessage({kind: 'pd-req', id, path: '/digest', payload: {_save: 'li_' + COLLECTION.replace(/-/g, '_'),
      data: {meta: {query: COLLECTION, fetched: results.length, collected: new Date().toISOString()}, results}}}, '*');
  });
}
JSON.stringify({pages, fetched: results.length, more, saved});
