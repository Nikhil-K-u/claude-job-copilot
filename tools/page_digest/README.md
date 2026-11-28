# page_digest

Keeps browser pages out of Claude's context. The page is summarised by Gemini (the user's own key)
and Claude only receives a small JSON digest: the step, the open questions with cids, the buttons, errors, notes
and any instruction-like page text (`suspicious`).

## Parts
- `server.py`: local server on 127.0.0.1:8765. Sends the page to Gemini and returns the digest. Walks a model
  fallback chain, falls back to a deterministic field list if every model fails, and caps at 30 digests a minute.
- `extension/`: the **Page Digest Bridge** Chrome extension (unpacked).
  - `bridge.js` runs on every page but does nothing until the page dispatches `pd-install`.
  - `sw.js` then injects `collect.js` into that tab and forwards digests to the server.
  - `collect.js` defines `__digest` and `__act` in the page.

Why an extension: a page's own `fetch` to localhost is blocked by strict CSP (LinkedIn) and stalls on Chrome's
local-network check (Talview, Lever, 2026-09-30). An extension's requests are bound by neither.

## Setup (once)
1. Key: `GEMINI_API_KEY` in `../.env` (parent folder, outside git) or `./.env` (gitignored).
   Models come from the shared `tools/gemini_client.py` (2026-10-05): the newest Flash first, then older Flash versions (`gemini-3.8-flash` → `3.7` → `3.6` → `3.5`), never Flash-Lite. Thinking is set to `low` for speed. **Several keys:** put `GEMINI_API_KEY_1`, `GEMINI_API_KEY_2`, ... (from different Google accounts) in `.env`. Free-tier Flash allows only 5 requests a minute and 20 a day per key and model, while tokens are never the limit. So every tool books each request in the shared `tools/gemini_quota.json` (file-locked, resets at midnight Pacific) and spreads requests across every key and model. A 429 marks that key and model as out for the minute or the day, from Google's `quotaId`. `python3 tools/gemini_client.py --quota` (or `gemini_tasks.py usage`) shows today's counts per key id; keys are never printed. A busy model (503/429) is retried twice, then skipped for 2 minutes by every caller. Optional overrides are `GEMINI_MODEL` and `GEMINI_FALLBACK_MODELS` (Lite names are ignored). `python3 tools/gemini_client.py --models` lists the Flash models your key can use.

   **Claude fallback (2026-10-05).** When Gemini can't answer (every key x model out for the day, the per-minute wait runs out, or repeated errors, or no key at all), `generate_json()` sends the same prompt to Claude through the headless CLI (`claude -p`, the user's Claude plan). It runs with no tools, no MCP servers and no project settings, and each call is capped at $1. All three tools get it: `gemini_tasks.py` (fit, rank, posting), `vet_url.py`, and the digest server (Gemini 45 s + Claude 60 s, inside the extension's 120 s). `CLAUDE_FALLBACK_MODEL` picks the model (default `sonnet`); `LLM_FALLBACK=off` disables it; `python3 tools/gemini_client.py --claude` tests it. Usage lines show `model: "claude:..."` with `cost_usd`, and `gemini_tasks.py usage` totals `claude_usd`. If both fail: `fit` stores the job as `unrated`/`new` (never low/skipped) and exits 2; `rank` lists `unscored` keys (they stay `new`) and exits 2; `posting` prints an error and exits 3; `vet_url` returns an uncached `caution`; the digest server falls back to the deterministic field list.
2. Chrome: `chrome://extensions` → Developer mode on → **Load unpacked** → choose `tools/page_digest/extension`.
   After editing any file in `extension/`, press the extension's reload button and reload open tabs.

## Each session
The server starts itself: `vet_url.py` (run before every URL) calls `ensure_server.py`, which starts
`server.py` in the background when `/health` doesn't answer (log: `server.log`). By hand:
`python3 tools/page_digest/ensure_server.py`. `--no-llm` on `server.py` gives deterministic lists only. Key test: `server.py --check`.

## `_save`: page data to a file (2026-10-06)
The Chrome tool cuts evaluate output at about 1,000 characters. So a page posts `{_save: "<name>", data: ...}` through the bridge (a `pd-req` message to `/digest`), and the server writes `job_scraper/inbox/<name>.json` (gitignored) with no model call. Names are limited to `[A-Za-z0-9_-]`. `tools/linkedin_collection.js` uses it for the LinkedIn Premium top-applicant list (/scrape Step 1e).

## `__autofill`: one call per form step (2026-10-05)
Why: on 2026-10-05 the server was down all session, so Claude read and filled every field itself, one
browser call per field, each call re-sending ~100k tokens of context. Now one call fills a whole step:

```js
document.dispatchEvent(new Event('pd-install'));
for (let i = 0; i < 30 && !window.__autofill?.result; i++) await new Promise(r => setTimeout(r, 100));
await __autofill({source: 'LinkedIn', expected: '<expected CTC>', wait: 40})   // {dry:true} = plan only
```

1. The page collects every field: the open dialog (else the page) plus same-origin iframes (iCIMS), radio
   and checkbox groups as one question, react-select options read from React, the question text from
   labels/legends/nearby text. Passwords and hidden inputs are skipped.
2. `POST /autofill`: `form_facts.py` answers name, email, phone, address, links, school, employer **locally**
   (these never reach a model); Aadhaar/PAN/passport/OTP fields go to `left` for the user. Everything else goes
   to Gemini in ONE call with the facts from `01-candidate-profile.md` (Claude CLI fallback). Answers that
   are not one of the field's options are dropped into `ask`, never forced.
3. The page applies the plan without sleeps (MessageChannel yields, so hidden windows don't stall):
   native setter, `<select>`, radio/checkbox click, react-select `selectOption`, ARIA comboboxes by press +
   option. It never presses Next or Submit.
4. Returns `{filled, failed, widgets, ask, left, empty_required, files, errors, llm}`: labels only, no values.

A slow Gemini answer can outlast one evaluate call (CDP stops at 45 s), so `__autofill` returns
`{pending:true}` after `wait` seconds and keeps working; `await __autofill.result()` collects it.
`__formStatus()` re-checks empty required fields and visible errors at any time.
First live run (a Greenhouse form, 2026-10-05): 19 fields in one call, 0 failures, 0 required left;
the whole application took 8 browser calls including the résumé upload and submit.

Facts live in one place: `form_facts.py` reads the profile. `python3 tools/page_digest/form_facts.py` prints
them. The agents (`.claude/agents/portal-apply.md`, `easy-apply.md`) no longer keep their own copies.

## Gemini first (2026-09-30)
Gemini usage on the user's key is low and Claude usage is what runs out, so reading and classifying go to Gemini wherever a tool
exists, and Claude reviews the compact result:

| Job | Tool | Claude's part |
|---|---|---|
| Is this URL safe to open? | `vet_url.py` (below) | act on the verdict |
| What is on this page / this form step? | `__digest(goal)` | act on cids |
| What should each form field be? | `__digest('ANSWERS')`, then `__fill(answers)` | review `answers`, resolve `ask`, handle `skip` |
| Which scraped jobs fit? | `python3 tools/gemini_tasks.py fit <enriched.json> --out <fits.json>` | read the high/medium lines, spot-check |
| What does this posting require, and does the CV cover it? | `python3 tools/gemini_tasks.py posting <file> --cv <cv.pdf>` | tailor from the JSON |
| How much Gemini has been used? | `python3 tools/gemini_tasks.py usage` | - |

Still Claude's own work: writing CVs and cover notes, truth-checking anything that goes out under the user's name, final review
pages before a submit, and anything the tools mark `ask`, `caution` or `suspicious`.

**`ANSWERS` mode.** `await __digest('ANSWERS')` returns `{answers:[{cid,q,do,value,basis}], ask:[…], skip:[…], actions, errors}`.
The facts come from the profile's "Standard application-form answers" plus a fixed work/education summary. Name, email, phone,
address and date of birth are stripped before the call and come back under `skip` ("agent fills"): Claude fills those itself.
Questions the facts don't settle come back under `ask`, never guessed. `await __fill(d.answers)` applies the list
(needs the extension reloaded once after 2026-09-30; until then loop over `__act`). Start a goal with `FULL:` to switch off
the output trimming (labels over 110 characters are shortened to their first and last parts).

**`fit` limits.** It reads the 1,500-character description from `enrich_jobs.py`, so a years requirement deeper in a posting is
missed (one posting was rated high but actually asked 3+). Check years on the live posting before applying. Years, level and scam rules are
re-applied in code after the model answers; `tools/gemini_rubric.md` is the rubric, kept in step with `CLAUDE.md`.

## Vet a site before opening it (`vet_url.py`)
the user's rule (2026-09-30): every URL is checked **before** it is opened in the browser.

```bash
python3 tools/page_digest/vet_url.py "<url>" ["<url>" ...]      # --no-llm for rules only, --refresh to skip the cache
```

One JSON line per URL; exit code 0 safe, 1 caution, 2 block.
- `safe`: open and use normally.
- `caution`: open read-only. Enter nothing, upload nothing, and tell the user the reasons.
- `block`: do not open. Tell the user.

How it decides: hosts on the trusted list (LinkedIn, Workday, Greenhouse, Lever, Ashby, Taleo, Oracle, SuccessFactors, Instahyre…)
pass without a fetch. Anything else is fetched here with urllib (HTML only, nothing runs), and these signals go to Gemini:
redirects, domain age (RDAP), HTTPS/HSTS/CSP, password and file fields, forms posting to other hosts, outside script hosts,
obfuscation, fee/deposit/WhatsApp/Telegram/download wording, a job-platform name on the wrong domain. Bare-IP, private-address and
punycode hosts are blocked by rule and the model cannot soften that. If Gemini is down, an otherwise clean page is `caution`, not `safe`.
Verdicts are cached per host for 7 days (`vet_cache.json`), so a batch of jobs on one board costs one check.

Limits: it reads the static HTML, so a page built by JavaScript shows little text (the check then rests on the domain and headers).
After opening, `__digest` still reports instruction-like page text under `suspicious`. Naukri and Indeed are never fetched by tools.

## Use (Claude in Chrome `javascript_tool`)
Install and digest in one call, once per page load (SPAs keep it between steps):

```js
document.dispatchEvent(new Event('pd-install'));
for (let i = 0; i < 30 && !window.__digest; i++) await new Promise(r => setTimeout(r, 100));
await __digest('application form: list open questions and the next button')
```

Then act by cid:

| Call | Does |
|---|---|
| `__act(cid)` | `el.click()` |
| `__act(cid,'press')` | full pointer/mouse sequence, for custom widgets that ignore `click()` |
| `__act(cid,'set',v)` | native value setter + input/change/blur |
| `__act(cid,'type',v)` | focus, select all, insertText: for inputs that ignore `set` (Workday, Amazon) |
| `__act(cid,'select','<option label>')` | native `<select>` |
| `__act(cid,'check',true)` | checkbox or radio |
| `__act(0,'pick','<option text>')` | visible `[role=option]` with that text (custom dropdowns, after opening them) |
| `__act(cid,'pt')` | `[x, y, innerWidth, innerHeight]` of the element's centre, for a real click. Scale by screenshot-width / innerWidth if they differ |

`__digest(goal, {raw: true})` skips Gemini and returns the deterministic list.
File inputs still need `find` + `file_upload`.

The digest is a model's reading: verify anything consequential (e.g. "already applied", "submitted")
with a direct JS check before recording it. `digest_log.jsonl` stores sizes and timings only.

## Fallbacks without the extension
`__digest` tries the bridge, then a direct fetch (1.5 s health probe), then a relay pop-up
(`127.0.0.1:8765/relay`, postMessage). For the pop-up on sites without a pop-up exception, call
`__relayButton()` and click (30,30) with the computer tool. Paste `extension/collect.js` by hand to install.

## Portal notes (learned 2026-09-29/30)
- **Real clicks beat JS clicks** on Workday footer buttons ("Save and Continue") and its prompt lists. Use `pt`.
- **Workday dropdowns:** real click on the `button[aria-haspopup=listbox]`, then `pick`.
  Prompt fields (source, skills, field of study): real click, type, Enter, wait for results, then real-click the row.
- **Amazon.jobs:** native selects work with `select`; text inputs need real typing or `type`. An apostrophe cut typing short there.
  The form re-renders on auto-save, so check values after typing.
- **Lever:** the resume `input[type=file]` is hidden, so get its ref with `find`. Location is an autocomplete: type with real keys and click a suggestion.
- **Greenhouse (react-select):** focus the input, press a real `ArrowDown` (or type a search term for async lists), then `pick`.
  Read values from the `[class*=single-value]` sibling.
- **Talent500:** custom dropdowns open on a real click; options are plain elements, real-click them.
- **SuccessFactors (2026-09-30):** Yes/No questions are `input[role=combobox]`; `press` the input, wait up to 3 s
  for the listbox named in `aria-controls`, then `press` the option inside **that** listbox (several stay in the DOM, so `pick` can hit the wrong one).
  Long lists (countries) show only the first 100: real-click the input, type the value with real keys, then press the option.
  The create-account page has no file input; the resume upload comes after the account exists.
- **LinkedIn Easy Apply (2026-09-30):** the dialog has no `role=dialog`; find it from the "Apply to …" heading. Buttons respond to `el.click()`.
  The resume step has no file input until "Upload resume" is clicked: patch `HTMLInputElement.prototype.click` to capture the
  file input and append it to `body` (no native picker opens), JS-click "Upload resume", then `find` + `file_upload`.
  "Follow <company>" is pre-ticked on the review page; untick it. Leave "top choice" alone (3 a month).
  Easy Apply and dialog buttons accept `el.click()`. Numeric questions reject scripted values ("Invalid input" stays): real triple-click, Backspace, then type.
  Helpers cannot be re-loaded with `eval` (CSP); resend them on each page. Batches over ~8 page loads time out and keep running in the tab.
- **Phenom apply forms:** `type` and real typing don't register; use `set`. Do selects first (they re-render and wipe text).
  The CV upload on step 1 is mandatory even though it reads as optional. Press Next with a real click: a JS `click()` on it hangs the evaluate call for minutes.
- **Workday extras:** state names can carry diacritics, so match by regex. A conditional question can appear mid-form and
  shift field order, so address dropdowns by label, not index. After submit, check Candidate Home for a "Complete Questionnaire" task.
- **Taleo (2026-09-30):** "Apply as Guest" needs only an email, no account. Native value setter + input/change/blur works
  for text; selects take `value` + `change` (dependent selects reload, so re-find fields by label each time). Buttons respond to `click()`.
  The resume radio reloads the page, so `find` the file input after choosing it.
- **Oracle Recruiting Cloud (…oraclecloud.com/hcmUI/CandidateExperience):** email only, no account or code. Native setter works for text and
  textareas; comboboxes need a pointer-event press, then press the `[role=gridcell]` option. ADD EDUCATION / EXPERIENCE / SKILL open an
  inline form whose save button has the same label. Fields that look optional can be required (variable pay, bonus, alternate phone).
- **Accenture myCareer (mycareer.accenture.com, 2026-09-30):** sign-in is the user's step (Azure B2C). Eight-step profile; step 2 needs a
  PAN number, which the user types. Nationality is a type-ahead; Citizenship is a cascading menu (click the country `menuitem`, then
  the citizenship option). Date of birth is read-only: open the calendar with a real click on its icon, then click `.mat-calendar-period-button`,
  page back with `.mat-calendar-previous-button` and click the year, month and day cells. Continue needs a real click.
- **Instahyre (2026-09-30):** applying is one click: "Apply now" on the job page turns into "Application sent!". Onboarding fields are
  selectize controls: reach the instance with `input.closest('.selectize-control').previousElementSibling.selectize`, then `setValue`/`addItem`
  with the option key (degree, university, industry, blocked companies). Skills: focus the input, type one skill, Enter. Keep your current employer on the
  profile's blocked-companies list.
- **Accenture myCareer extras:** the skills and other type-aheads render results 2-4 s after typing; wait and look before clicking, or the
  click lands on the previous search's list. Step 7 is a live camera photo (the user's step). Never dump every input's value: the PAN field is among them.
- **PeopleStrong:** "Apply" only works once Basic, Personal and Resume profile sections are complete; needs a permanent address.
- **When the user is away (Chrome window hidden, 2026-09-30):** `document.visibilityState` is `hidden`, `requestAnimationFrame` never fires and
  long `setTimeout` waits inside one evaluate call time out. LinkedIn job pages stay as skeletons, so leave LinkedIn for when the user is back.
  Instahyre still works: keep each JS call free of sleeps and put `computer wait` actions between calls instead.
- **Instahyre recommended jobs:** `/candidate/opportunities/?matching=true`; "View job »" opens an overlay with `button.btn-primary.new-btn`
  ("Apply"). After applying, the overlay jumps to the next job and the list re-orders, so open each job by title, not by index.
- **Greenhouse (job-boards.greenhouse.io), works with the window hidden:** text fields take the native setter; file inputs take `file_upload`.
  Dropdowns are react-select: from `.select__control`, walk up the `__reactFiber$` chain to the props that have `onChange`, `options` AND `value`
  (the controlled one, not the first match) and call `onChange(option, {action:'select-option'})`. Set ONE dropdown per evaluate call: several
  in one call overwrite each other. Re-check with a submit; fix whatever still says "required". Questions come from
  `boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?questions=true` (curl), so the form can be planned before opening it.
- **Chrome tool output filter:** it blocks results that look like `key = value` lists or contain query strings or reCAPTCHA tokens. Return JSON arrays and skip `g-recaptcha-response`.
- **Screenshots are the expensive part.** Prefer `__digest` or a compact JS read; take a screenshot only when a click fails.

### SmartRecruiters oneclick-ui (2026-10-11)
`__autofill` sees 0 fields: the inputs live in web-component shadow roots, which the accessibility tree (`read_page`/`find`) also misses. Hand-fill recipe that worked:
- Navigate straight to the `/oneclick-ui/company/<Co>/publication/<id>` URL from the "I'm interested" link; wait ~3 s.
- List inputs with a recursive `shadowRoot` walk; set text fields by id with the native value setter, then dispatch `input` + `change` with `{bubbles:true, composed:true}`.
- City is a typeahead: real `computer` triple_click + type, wait ~1.5 s, click the suggestion.
- Resume: add a temporary light-DOM `<input type=file>` to `document.body`, `file_upload` on its ref, copy the file into the shadow input (`#spl-dropzone-file-input-1`) via `DataTransfer`, dispatch `input` + `change`, remove the temp input.
- Consent checkbox and Submit need real mouse clicks.

### Ashby: script-set values don't register (2026-10-15)
Ashby's React form ignores values set by `__autofill`/JS (`.value=` plus input/change events) on some text fields: Submit then fails with "Missing entry for required field: Name / Current Compensation Details", or silently resets the form. Retype those fields with real keystrokes (computer `type` action) before submitting, and confirm the "Your application was successfully submitted" page before reporting SUBMITTED.

## Phenom: tab freezes after resume upload (2026-10-15)
On some Phenom apply flows every JS call and screenshot timed out right after the resume `file_upload`, most likely because a modal or native dialog was blocking the page. Ask the user to dismiss the dialog or reload the page, then re-run autofill. On a retry, fill the fields before uploading the resume, and skip the resume-parse prompt.

## Eightfold: dropdowns ignore clicks and autofill (2026-10-15)
Eightfold comboboxes (Title, Country of Residence, consent, phone country code) show the typed text but do not commit it, so Submit fails validation. Coordinate clicks make the page jump. What works: clear the field, type the value, ArrowDown to open the list, ArrowDown onto the option, then Enter twice. Check that each error has cleared. Setting Country of Residence adds a new required field, "What country are you based in?".
Update (same day): filling every field before the upload did NOT help. The Phenom form froze again right after `file_upload`, with step 1 complete and valid. The upload itself is the trigger: probably Phenom opens a native file chooser or upload modal that the extension can't see. Next time, try attaching the PDF without `file_upload`: fetch it in page JS from the local digest bridge, build a `File`, assign it to the input through `DataTransfer`, and dispatch `change`.

### Zoho Recruit (`*.zohorecruit.com/.in`), added 2026-10-19
- **Dropdowns** are Lyte components (`lyte-drop-button` → `lyte-drop-item`), not ARIA widgets. `collect.js` now collects them as comboboxes, but labels come out as "Month"/"To" and the options only render after `button.click()`. If `__autofill` reports them under `ask`, set them in one JS call: click the button, wait 500 ms, then click the visible `lyte-drop-item` whose text starts with the wanted value. On one form the order was: edu From month/year, edu To month/year, exp From month/year, exp To (disabled when "I currently work here" is ticked).
- **Skill Set** is a chip list (`ul.skl-selected-skill`). For each skill: `focus()` the `#-add-skills` input, `execCommand('insertText', false, skill)`, then dispatch keydown/keypress/keyup Enter. Check that the chips exist; the "Skill Set cannot be empty" message is stale until the form is submitted.
- **Education/Experience** blocks are plain inputs named `<id>_1`. Fill them from the profile, and tick "I currently work here" for the current job.
- A CAPTCHA sits above Submit, so it stays with the user. Everything else must be filled before handing back.
