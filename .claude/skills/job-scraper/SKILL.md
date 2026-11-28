---
name: scrape
description: >
  Finds new job postings matching your profile via installed portal-search CLIs
  (LinkedIn, local job boards, and any skills added with /add-portal). Deduplicates
  across runs. Triggers on: job scrape, find jobs, search jobs, new jobs, job search,
  scrape jobs, /scrape
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(bun --version), Bash(bun run .agents/skills/*/cli/src/cli.ts *), Bash(python tools/job_key.py:*), Bash(python3 tools/job_key.py:*), WebFetch, WebSearch, Agent, AskUserQuestion
---

# Job Scraper

---

## How It Works

This skill searches job portals using the **installed portal-search CLIs** in
`.agents/skills/` (plus WebSearch as a fallback), using queries from your profile.
It deduplicates against previously seen jobs and the application tracker, and
presents new matches with a quick fit assessment.

## Invocation

The user triggers this skill by saying things like:
- "Find new jobs"
- "Scrape for jobs"
- "Any new positions?"
- "/scrape"

Optional arguments:
- A focus area, e.g. "/scrape data science" or "/scrape geophysics"
- "broad" to run all search categories, e.g. "/scrape broad"
- "health" to run the portal health check only (Step 4.75), without searching, deduplicating, or presenting jobs - e.g. "/scrape health", or "/scrape health jobnet" to probe one portal even if disabled

---

## Execution Steps

### Step 0: Load State

1. Read `job_scraper/seen_jobs.json` (create if missing - start with `{"seen": {}}`)
2. Read `job_search_tracker.csv` to extract already-applied companies+roles
3. Read `search-queries.md` (this directory) for the search strategy

### Step 1: Search

Read `search-queries.md` (this directory) for the search strategy. By default, run the top 3 priority query categories. If the user said "broad", run all categories. If the user specified a focus area (e.g. "data science"), prioritize queries from that category.

**Use the installed CLI tools as the primary search mechanism.** Fall back to `WebSearch` only for portals that do not have a CLI skill, or if `bun` is unavailable on the system.

#### 1a. Check bun availability

```bash
bun --version
```

If this fails (bun not installed), skip to **1c (WebSearch fallback)** for all portals and note the fallback in the Step 5 output.

#### 1b. Run CLI tools (primary — run these in parallel where possible)

**Standard run (2026-10-05): one command, never a hand-typed shell loop.**

```bash
python3 tools/run_portals.py <run>     # don't pass --jobage: it is automatic
```

**Speed (2026-11-28):** leave `--jobage` out. It defaults to days since the last complete scrape + 1 (clamped 2–14, recorded in `job_scraper/last_scrape.json`), so the every-2-days cadence fetches about 3 days, not 7. `enrich_jobs.py` runs 6 parallel freehire lanes (`LANES`), and `gemini_tasks.py fit` decides 3+ yrs / closed / level-2 / scam-flag jobs in code without an LLM call (about 40% of a run). Don't hand-split `fits_3plus` files any more.

It reads the queries from `portal_queries.json` (this directory; edit queries there) and runs every enabled portal in parallel. LinkedIn is capped at 2 concurrent searches and retries once after a 429. It reads **several pages per query**: 3 for LinkedIn, and up to 25 × 100 for freehire, which is effectively every match. Paging stops early on a short or repeated page. It writes one file per query (`li_NN.json`, `fh_NN.json`, `ih_NN.json`, `wk_NN.json`, `ats.json`) with `meta {query, pages, fetched, total, last_page_full}`. Feed those to `pool_jobs.py pool` as in Step 2.

**Check the exit code before pooling (2026-10-19).** Network errors (DNS `ENOTFOUND`, timeouts, resets, 5xx) retry twice with 15 s / 45 s backoff. Exit **3** means the machine was offline at start and nothing ran: wait for the network, then run again. Exit **2** means some files still lost results to network errors, listed under `failed`. Rerun just those with `python3 tools/run_portals.py <run> --retry-failed [--jobage N]` until it exits 0, and only then pool. If a portal still fails after two retries, pool anyway and name it in the Step 5 summary as **not searched this run**. Why: on 2026-10-19 a DNS outage emptied 32 of 54 files (every ATS board, Instahyre and Weekday query), the runner exited 0, and the half-empty run was pooled and fitted as if complete.

Why: reading one page per query saw 25 of 1,760 freehire matches and 10 LinkedIn results per query, so Atlassian's "Software Engineer" (REQ-2026-3288, posted 2026-09-30) never reached the pool. Don't narrow freehire with `--category`, because unclassified postings (category null) drop out. Atlassian's careers boards are iCIMS, which `ats-search` now reads.

The per-portal notes below explain each CLI's flags for one-off searches.


Discover all installed portal CLI skills by reading every `SKILL.md` found under `.agents/skills/*/SKILL.md`. Each file documents that portal's exact CLI flags and usage examples. **Use each portal's own documented interface — do not guess flags.** This approach automatically includes any new portals added via `/add-portal` without requiring changes to this file.

**Honor the `enabled` toggle.** A portal is enabled unless its `SKILL.md` frontmatter sets `enabled: false` (a missing key means enabled — the default). Skip each disabled portal and record it for the Step 5 summary. A fork can thus keep a portal installed but sit out a run without deleting its directory.

For each **enabled** portal skill:

1. Read its `SKILL.md` to find the correct `bun run …` invocation and supported flags.
2. Translate the query terms from `search-queries.md` into that portal's flag format (e.g. `--key`, `--search-string`, `--query`, filter codes — whatever the portal's SKILL.md specifies).
3. Scope to the last 14 days using the portal's supported recency **filter** flag (`--jobage`, `--since <YYYY-MM-DD>`, etc. — as documented per portal). A portal with **no recency flag** (jobdanmark offers none) still gets scoped: every portal's search output carries a `date` field, so filter client-side — drop results whose `date` is older than 14 days after the call returns, and never invent a flag the portal's SKILL.md does not document (the CLIs reject unknown flags). `--order PublicationDate` is a sort, and a sort is not a filter — pairing it with a `--limit` is a defensible approximation on a portal that offers nothing better (jobnet), but apply the client-side date filter on top all the same.
4. Cap results to ~20 per call using the portal's limit flag.
5. Use `--format json` for machine-readable output.

Run all portal CLI calls in parallel where possible using the Agent tool. Collect all `results` arrays into a single pool for Step 2, keeping each result tagged with its source portal skill (for Step 2 `detail` lookups).

If a CLI tool exits with a non-zero code, log the error message and continue — do not abort the whole search.

#### 1c. WebSearch fallback

Use `WebSearch` for:
- Portals listed in `search-queries.md` that do **not** have a corresponding directory under `.agents/skills/`
- Any portal whose CLI fails at runtime
- When bun is unavailable (Step 1a failed)

Use the site-specific query strings from `search-queries.md` directly as WebSearch queries for these portals.

Tag each fallback result as WebSearch-sourced, keeping the portal tag when the fallback stands in for an installed portal whose CLI failed. Step 4 persists this as the entry's `source`, and Step 5 reports which portals ran on the fallback this run.

#### 1d. Job-alert emails (when the Gmail connector is available)

Portals that cannot be automated, such as Naukri (robots.txt blocks AI agents) and Indeed (bot wall), still reach the user as **alert emails**. Follow `email-alerts.md` (this directory) to read them through the Gmail connector and run `tools/parse_job_alerts.py`. Merge the parsed results into the Step 1 pool with `source: "email"` and their `portal` tag (`email-naukri`, `email-linkedin`, ...). Skip this step silently if the Gmail tools are not connected, and note `email alerts: not connected` in the Step 5 summary.

#### 1e. LinkedIn Premium "top applicant" list (logged-in Chrome)

If you have LinkedIn Premium, the list of jobs where LinkedIn rates you a **top applicant** is visible only when you are logged in, so the guest CLI never sees it.

1. `python3 tools/page_digest/vet_url.py "https://www.linkedin.com/jobs/collections/top-applicant/"`. This also starts the digest server.
2. Open that URL in a Claude in Chrome tab. Paste the whole of `tools/linkedin_collection.js` into `javascript_tool`. Each call reads up to 6 pages and returns `{pages, fetched, more, saved}`.
3. While `more` is true, paste it again on the same tab; it carries on from where it stopped. The last call saves the list through the Page Digest Bridge to `job_scraper/inbox/li_top_applicant.json`. The Chrome tool cuts output at about 1,000 characters, so never read the rows back through it.
4. `cp job_scraper/inbox/li_top_applicant.json <run>/li_top.json`. The `linkedin-search=<run>/li_*.json` input then pools it with the CLI results. Its URLs are `/jobs/view/<id>/`, so `linkedin-search detail` enriches them as usual.

Each record carries `source: "linkedin-top-applicant"`, which is kept in the pool and in `seen_jobs.json`. In Step 5, mark these jobs **⭐ top applicant**. If the window is hidden (`document.visibilityState` is `hidden`), LinkedIn renders empty cards. Leave this step until the user is back and say so in the Step 5 summary. "Top applicant" is LinkedIn's guess, not a fit decision: the experience gate in Step 3 still applies. The location filter drops jobs in other countries, such as "Germany (Remote)", through `location_block_regex` in `filters.json`.

### Step 2: Fetch & Parse

**Standard pipeline. Use these tools every run; never hand-roll pooling scripts.** Save each portal call's JSON output under one scratch run directory (e.g. `li_1.json`, `fh_1.json`, `ats.json`, `email.json`), then:

```bash
# 1. pool + dedupe + cross-listing + pre-filter (under a second for ~500 postings)
python3 tools/pool_jobs.py pool \
  --input "linkedin-search=<run>/li_*.json" --input "freehire-search=<run>/fh_*.json" \
  --input "instahyre-search=<run>/ih_*.json" --input "weekday-search=<run>/wk_*.json" \
  --input "ats-search=<run>/ats.json" --input "email-naukri=<run>/email.json" \
  --out <run>/pool.json --enrich-out <run>/enrich_in.json
# 2. experience gate input
python3 tools/enrich_jobs.py <run>/enrich_in.json > <run>/enriched.json
# 3. after deciding fits (Step 3): write {url: "high"|"medium"|"low"} to <run>/fits.json, then Step 4 store
```

`pool_jobs.py pool` does the following:
- **Merges duplicates within the run** by normalised company and title. "Backend Engineer (Go) – AI…" and "Backend Engineer Go – Ai…" are one job.
- **Keeps the most direct link:** employer ATS or careers page first, then job board, then mirror (Weekday, Telegram). The ranking lives in `filters.json` → `url_rank`, and every other link goes to `alt_urls`.
- **Groups mass postings.** The same company and title in several cities becomes one record with `locations`.
- **Dedupes against `seen_jobs.json`** by URL (including stored `alt_urls`) or normalised company and title. When a seen job reappears with a more direct link, it's reported under `upgrades`.
- **Flags agency cross-listings.** The same title and city from an agency (per `filters.json` `agency_company_regex`) and from a direct employer is marked on both records, so you apply through one channel, preferably direct.
- **Pre-filters** with `.claude/skills/job-scraper/filters.json`, the **single source of truth** for title keywords, location terms and agency patterns. Rejected postings keep a `reject_reason`.

Its `meta` block gives the run's counts for the Step 5 summary.

It calls each portal's own `detail` command (portals run in parallel, each paced separately) and never fetches alert-email sources such as Naukri. For each job it returns:
- `experience` `{min, max, source: title|body|slug|none, evidence, conflict}`, where the title range wins over the body and `conflict` marks a title/body mismatch. "Degree OR N years" counts as min 0.
- `flags`: `fresher_ok`, `rotational_shifts`, `night_shift`, `service_bond`, `immediate_joiner`, `fee_requested`, `telegram_or_whatsapp_link`
- `active`, `location`, `deadline`, and a 1,500-character description

**Titles lie.** On the 2026-09-27 run most "Associate", "L1" and "Engineer II" postings needed 3–5+ years, so fit is decided by the **experience gate** in Step 3, not by the title. Keep the batch to the title-filtered shortlist, which was about 40–220 jobs; enrichment costs one request per job.

For each promising result from Step 1:

**From CLI results:** Search output already includes title, company, location, date,
and URL. For jobs worth a deeper look, fetch full detail with that portal's `detail`
command (see its SKILL.md — do not guess flags) to extract **key requirements**,
**application deadline**, and a brief description snippet.

**Closed-at-source detection:** `linkedin-search detail` also returns `isActive`.
`false` means the posting page itself renders LinkedIn's "No longer accepting
applications" banner — the job died between being indexed and being fetched (expired
LinkedIn URLs redirect to *similar live jobs*, so a search hit can be a ghost). Mark
such a job, never silently drop it: write its entry to `seen_jobs.json` in Step 4 with
`"status": "expired"` and leave it out of the Step 5 presentation — an absent entry
looks identical to a job never seen, and the recorded status is what makes a later
ghost report self-triaging. `isActive: true` is only the absence of that banner, not
proof the posting is open; deadlines and dead URLs remain `/rank`'s job.

**From WebSearch results:** Use `WebFetch` on the posting URL and extract the same
fields manually. If it returns HTTP 403, retry with browser headers via curl per
`.claude/skills/job-application-assistant/09-web-research.md` before giving up — most
bank and corporate sites reject WebFetch's user agent while serving browsers normally.

**Store a URL that actually resolves to the posting.** A listing-page URL with a
`#fragment` appended (`.../jobs/ciso/#ikerian`) is not a posting: it fetches fine and
returns unrelated job titles, which makes every later `/rank` and `/apply` run fail on
that entry. When WebSearch only yields a listing page, search the employer's own careers
site for the role and store that URL instead, or drop the candidate rather than saving a
fragment link.

For every candidate:
- Skip if the URL matches any existing `seen_jobs.json` entry, regardless of
  that entry's key. This preserves dedup continuity for postings stored under
  the pre-helper key rule while new entries use the canonical key from Step 4.
- Otherwise, skip if the company+title combo already exists in `seen_jobs.json`
- Skip if the company+role already appears in `job_search_tracker.csv`

### Step 2.5: Mass-Posting Detection (within this run)

A distribution pattern worth flagging to the user as a caution signal, not as an accusation against the employer - it describes how a listing is being distributed, not a verdict on whether the company is legitimate. It alone proves nothing is wrong (companies do legitimately hire the same role across several cities); flag it so the user can factor it in when deciding whether to invest time, don't downgrade fit or silently exclude the result because of it.

If two or more results in this run's pool (from the same company, or sharing the same req/job ID visible in the URL or title) have substantially the same description and differ only in city/location/title, don't present them as separate rows. Consolidate into a single row and note the spread, e.g. "posted identically across 6 cities (BR, MX, GT)".

### Step 3: Quick Fit Assessment

**Standard tool (2026-09-30: Gemini first).** Don't rate the list by hand:

```bash
python3 tools/gemini_tasks.py fit <run>/enriched.json --out <run>/fits.json --details <run>/fits_details.json
```

It rates every candidate (Gemini first; Claude via `claude -p` when Gemini has no quota left) against `tools/gemini_rubric.md`, re-applies the years, level and scam rules in code, writes `fits.json` for the store step, and prints one line per high/medium job. Exit code 2 means some jobs went unscored by both LLMs: they print as `UNSCORED`, are stored as `unrated`/`new`, and need an in-session rating or a later `/rank`. Review those lines, correct any you disagree with in `fits.json`, and check the years on the live posting before applying (it only sees the first 1,500 characters). The rules below are what it applies.

For each new job, do a rapid fit check (NOT the full evaluation from `04-job-evaluation.md` - just a quick signal):

- **High match**: Role directly involves your core skills
- **Medium match**: Role is adjacent to your experience
- **Low match**: Role requires significant skills you lack

**Experience gate** (from Step 2's `experience.min`, with the candidate at about 1 year; see CLAUDE.md):

| `min` | Effect |
|---|---|
| 0–1 | fits; no cap |
| 2 | stretch; fit capped at **medium**, say "asks 2 yrs" |
| ≥ 3 | fit **low**; skip (unless on the priority-override list in `04-job-evaluation.md`) |

**Level gate ("not L2"):** titles graded above entry level (Engineer II / 2, SDE-2, L2/L3, Senior Associate, Specialist 3) are filtered out in `filters.json`, and a posting whose *body* grades it that way (e.g. LinkedIn's "Career Stage: Senior Associate") is **low** even when the title looks junior. Rationale: for an entry-level candidate, level-2 and senior-graded roles are close to unreachable.
| `null` | unknown, so don't penalise. Mark "check exp", which is common for Instahyre |

When `experience.conflict` is true, show both numbers in the Title cell (e.g. "⚠ title 1–2 yrs, body 3+"). Surface `flags` as ⚠ notes: shifts, bonds and immediate-joiner demands against a 2-month notice period. `telegram_or_whatsapp_link` or `fee_requested` makes the row **low** with a trust note, per `search-queries.md` → Trust / scam flags.

**Language override:** before assigning a match level, check the posting against `04-job-evaluation.md`'s Language Gate (a required language you haven't declared at all in your CLAUDE.md Languages table). A required language that's entirely undeclared overrides skill fit: mark it **Low** regardless of how well the skills align, and name it in the highlight bullets so it isn't buried under an otherwise-good-looking match. A **declared** language at a requirement that reads higher than your declared level is *not* an override — score fit normally, but add a red-flag bullet under that job's highlights (Step 5) quoting the posting's requirement next to your declared level, so the gap is visible without being auto-downgraded.

### Step 4: Deduplicate & Store

**Standard store step:**

```bash
python3 tools/pool_jobs.py store --pool <run>/pool.json --enriched <run>/enriched.json \
  --fits <run>/fits.json --date YYYY-MM-DD
```

It writes every new record (candidates and filtered-out postings) with the `job_key.py` key. It carries over `alt_urls`, `portals`, `locations`, `experience_min`, `flags`, `cross_listing` and `skip_reason`, and marks `active: false` postings as `expired`. It applies the pool's URL upgrades, keeping the old link in `alt_urls`. It also swaps a mirror link for the posting's own `apply_url` from `enrich_jobs.py` whenever that link is more direct. Candidates missing from `fits.json` are stored as `low`/`skipped`. Existing entries and `/rank` fields are never deleted. The rules below describe what it does.

1. Derive each entry's key with the helper, never by slugifying in the moment:

```bash
python3 tools/job_key.py --company "<company>" --title "<title>" --url "<url>"
```

It prints one line: the canonical key for that posting. The key must be a pure function of the posting, because two runs that slugify differently store the same job twice and defeat the dedup this step exists to provide. The helper also length-caps long titles and disambiguates the cap with a hash of the full slug, so a truncated title is stable across runs and two different long titles never collide. `python3 tools/job_key.py --audit` reports entries in an existing state file that predate this rule; it only reports, and never rewrites keys, since a rewritten key breaks the tracker's own company+role matching.

2. Add ALL fetched jobs (new and skipped) to `seen_jobs.json` with structure:
```json
{
  "seen": {
    "<key from tools/job_key.py>": {
      "title": "...",
      "company": "...",
      "url": "...",
      "first_seen": "YYYY-MM-DD",
      "posted_date": "YYYY-MM-DD" | null,
      "deadline": "YYYY-MM-DD" | null,
      "fit": "high/medium/low",
      "status": "new/skipped/ranked/expired",
      "portal": "<source portal skill, e.g. jobindex-search>",
      "source": "cli/websearch"
    }
  }
}
```

The `portal` field records which CLI skill produced the job (results are already tagged per portal in Step 1b - persist that tag here). Entries written before this field existed lack it; the health check (Step 4.75) attributes those by matching the URL's domain against each portal's base URL, so do not backfill.

The `source` field records which mechanism produced the entry: `cli` for Step 1b portal-CLI output, `websearch` for the Step 1c fallback. This is what keeps a ghost-job report diagnosable after the run's summary is gone: a stored entry whose URL later resolves to nothing (or to a different job) reads very differently depending on whether it came from live CLI output or from a search index that can be weeks stale - and a presented job with no entry here at all points at fabrication, which Rule 1 forbids. Entries written before this field existed lack it; never backfill it - the mechanism was not recorded.

`/rank` extends this schema additively: ranked entries also carry `rank_score` (0–100 overall score), `rank_verdict` (fit band, e.g. "strong fit"), `rank_date` (ISO date of ranking), the veto fields `location_verdict` and `language_gate` (both PASS/FAIL/FLAG) with `language_note` (the quoted requirement explaining a non-PASS), and `strengths`/`gaps` (1-3 verbatim bullets each, copied from the scoring agent's findings). The `status` field is set to `"ranked"`. Do not drop any of these fields when re-writing entries. Entries ranked before `strengths`/`gaps` existed simply lack them; readers tolerate their absence and never backfill by guessing. Entries ranked before the verdict rename may carry a legacy PASS/FAIL/FLAG string in `location` - read that as the verdict when `location_verdict` is absent; in fresh entries `location` is always a place, never a verdict.

`deadline` is a base field rather than a `/rank` extension: Step 2's detail fetch already extracts the application deadline, so it is written when the job is first seen and refreshed by `/rank` Step 4 when a scoring agent returns a different value. `null` means the posting states no deadline; a missing key means the entry predates this field - **never infer a deadline** from either, and never backfill by guessing.

`posted_date` is the posting's own publication date, taken from the `date` field Step 2's contract already guarantees on every portal CLI's search output. Step 1b uses that date to scope the run to the last 14 days and then drops it, so nothing downstream can distinguish a posting published yesterday from one published two years ago - `first_seen` is when this scraper first saw the entry, not when the employer posted it. Persisting it makes Step 1b's window auditable after the run and gives `/rank` a freshness signal to weigh, instead of rediscovering the date and recording it in prose that nothing reads. That gap landed for real: a freehire-search posting dated 2024-05-13 was scraped and ranked Strong Fit at position 1 of 133, its own scoring note observing the listing "may be long stale" with nothing able to act on it. `null` means the portal returned no date for that result (the CLIs emit `date: null` when a listing omits it); a missing key means the entry predates this field - **never infer a posting date** from either, and never backfill by guessing.

3. Only present jobs NOT already in the seen list (matched by URL or
   company+title) or tracker.

### Step 4.5: Generate Referral Contact Links (High & Medium Fit Only)

For every job from this run with `fit` of **high** or **medium** (skip low-fit jobs),
build two LinkedIn people-search URLs so the user can find a recruiter or team member to
reach out to for a referral or a warm intro. This is deliberately a link-generation step,
not an automated lookup: no scraping, no third-party API, zero runtime dependencies or
credentials required.

**A. Recruiters / Talent Acquisition (the referral path)**
```
https://www.linkedin.com/search/results/people/?keywords=<url-encoded "<Company Name> recruiter">&origin=GLOBAL_SEARCH_HEADER
```

**B. Role/team peers (informational-outreach / warm-intro path)**
```
https://www.linkedin.com/search/results/people/?keywords=<url-encoded "<Company Name> <role keyword>">&origin=GLOBAL_SEARCH_HEADER
```
Use a short keyword drawn from the posting's title for `<role keyword>` - e.g. a posting
titled "AI Program Manager" becomes `"<Company Name> AI Program Manager"`.

Both links are for the user to open and browse themselves - never fetch or scrape the
LinkedIn people-search result pages programmatically. Never fabricate contacts or claim a
specific person was found; these are search links, not results.

### Step 4.75: Portal Health Check

Scraper-based portal CLIs rot silently: when a portal changes its markup, the parser usually exits 0 with zero results or with null/garbled fields, and the Step 1c fallback never fires because it only triggers on hard failure. This step catches that from evidence the run already holds.

**Free pass (no extra requests).** For each enabled portal that ran in Step 1b:

- **Degraded scan:** inspect the results it returned this run. Flags: `company` null or empty on every result, empty titles, undecoded entities (`&amp;`) or HTML fragments in titles, URLs that do not point at the portal. Any of these means the parser is half-working and `/scrape` is silently collecting junk.
- **Yield history:** if the portal returned zero results across all of this run's queries, check whether `seen_jobs.json` holds prior entries from it (via the `portal` field, or by matching URL domains for entries predating the field). A portal that produced jobs on earlier runs and produces nothing now is suspect - the same queries worked before.

**Escalation (bounded, on suspicion only).** A suspect portal gets **one** sentinel probe: run its documented `search` with the example query from its own SKILL.md (that query provably worked when the skill was registered), the portal's limit flag capped at 3, `--format json`. If that returns nothing, retry **once** with a single common word. Only then is the verdict **broken**. A 429 or block page is **never** evidence of breakage - record the portal as **inconclusive (rate-limited)**, back off, and do not retry.

**Verdicts.** Healthy portals get silence - no table, no line. Anything else surfaces in the Step 5 summary as a health line.

**Probe-only mode (`/scrape health`).** Skip Steps 1-4 and this step's free pass (there is no fresh run to scan); instead probe every installed portal directly - enabled ones by default, a disabled one only when named explicitly (e.g. `/scrape health jobnet`). Each portal gets the sentinel probe above, the degraded criteria applied to whatever it returns, and - since the user explicitly asked for diagnosis - one `detail` fetch on the first result of each healthy portal (description must be readable decoded text; a failure downgrades to degraded). Report all statuses in this mode, including healthy. Volume stays bounded: one search, at most one retry, at most one detail per portal.

### Step 5: Present Results

Present new jobs in a table sorted by fit (high first). When Step 1b skipped
portals (`enabled: false`), report them with the `skipped (disabled):` line below
so opting one out stays visible rather than silent; omit the line when nothing
was skipped. When any portal's results came from the Step 1c fallback this run
(bun unavailable, or its CLI failed at runtime), report it with the
`fallback (websearch):` line - fallback results come from a search index that
can be stale, so the reader should know which rows carry that caveat; omit the
line when every portal ran its CLI. When `pool_jobs.py` reports `meta.truncated_searches` (a search where the portal had more results than were fetched), add one `truncated:` line listing them, e.g. `truncated: linkedin-search ×16 (3 pages read, more exist), instahyre 'python' 70/263`. Coverage gaps should be visible, never silent. When Step 4.75 found a portal degraded, broken, or inconclusive,
add one `health:` line per suspect portal (healthy portals get no line); after
the report, offer to set that portal's `enabled: false` so `/scrape` stops
running it (and covers it via the Step 1c fallback) until it is fixed - only
edit the toggle with the user's confirmation, and never edit anything else in
the skill.

```
## New Job Matches - YYYY-MM-DD

Found X new positions (Y high, Z medium, W low match).

skipped (disabled): <portal-name>, <portal-name>

fallback (websearch): <portal-name>, <portal-name>

truncated: <portal> ×<n> searches (<fetched> of <total>)

health: <portal-name> - degraded (company null on all 12 results); parsing anchors in .agents/skills/<portal-name>/url-reference.md
health: <portal-name> - broken (0 results for the SKILL.md test query and a broader retry); parsing anchors in .agents/skills/<portal-name>/url-reference.md

| # | Fit | Title | Company | Location | Deadline | URL |
|---|-----|-------|---------|----------|----------|-----|
| 1 | High | ... | ... | ... | ... | [Link](...) |

If Step 2.5 flagged a mass-posting pattern, note it in the Title cell (e.g. "Frontend Developer (posted in 6 cities)") rather than burying it. Do the same for a declared-language-insufficient-level flag from the Language Gate (e.g. "Backend Engineer ⚠ fluent English required") - both are signals the user should see at a glance, not just in the detail highlights below.

### High-Match Highlights
For each high-match job, add 2-3 bullet points:
- Why it matches your profile
- Key requirements to check
- Any red flags (including mass-posting signals from Step 2.5)

### Contacts
For each high/medium-fit job from Step 4.5, add a short contacts block with the two
LinkedIn search links:
- Recruiters/TA search link, for the referral path
- Role/team-peer search link, for the warm-intro / informational-outreach path
```

After presenting, ask:
> "Want me to evaluate any of these in detail? Just give me the number(s)."

If the user picks a number, invoke the **job-application-assistant** skill workflow (fit evaluation first, then CV + cover letter if approved).

If the run found many new jobs (roughly 8+), also suggest `/rank` - it batch-scores all new postings against the full fit framework and returns a ranked shortlist, which beats eyeballing a long table. (`/rank` sets the `ranked` and `expired` status values in `seen_jobs.json`; treat both as already-seen for dedup purposes.)

### Step 6: Update Tracker (Optional)

If the user decides to apply to any job, the tracker row is written by **job-application-assistant Step 3b**, which Step 5 already routes into - do not add a second row here. Only when the user says they applied to something outside that path, add a row using the header and the match-then-update rule in `/outcome` Step 1.

---

## Important Rules

1. **Never fabricate job postings.** Only present jobs from actual CLI search/detail output or WebSearch/WebFetch results.
2. **Respect deduplication.** Always check seen_jobs.json AND job_search_tracker.csv before presenting.
3. **Focus on configured geographic area.** Skip jobs that require relocation or are clearly outside commute range.
4. **Only open positions.** Skip postings with expired deadlines or those marked as closed.
5. **Be efficient with detail fetches.** Don't run `detail` or WebFetch on every search hit — pre-filter by title/snippet, then fetch only promising matches.
6. **Parallel searches.** Run portal CLI searches in parallel; use WebSearch only for gaps the CLIs don't cover.
7. **No automated people lookups.** Referral contacts (Step 4.5) are LinkedIn search links only - never fetch or scrape LinkedIn people-search result pages programmatically.
8. **Health checks are bounded and honest.** Step 4.75 spends at most one probe, one retry, and (in `health` mode) one detail fetch per portal - a diagnosis, not a crawl. A rate-limit is never evidence of breakage. Health verdicts come only from observed CLI output; a portal that could not be tested is reported as inconclusive, never guessed. The `enabled` toggle is the only thing the health check may edit, and only with confirmation.
9. **Flag distribution patterns, never accuse.** The mass-posting signal (Step 2.5) describes how a listing is being distributed, not a claim that the employer is a scam. Never name a company as fraudulent or untrustworthy - present the observation and let the user decide.
