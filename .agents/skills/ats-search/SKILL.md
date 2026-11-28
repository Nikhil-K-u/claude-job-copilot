---
name: ats-search
version: 1.0.0
description: >
  Use this skill to search the OWN career boards of tracked companies through the
  public job-board APIs of Greenhouse, Lever, Ashby, SmartRecruiters, Workday, iCIMS, Oracle Recruiting Cloud, Eightfold (Microsoft) and amazon.jobs - live,
  real-time listings straight from the employer (Visa, Mastercard, CrowdStrike,
  PwC, Salesforce, NVIDIA, Micron, Glean, Zscaler, Okta, Rubrik, Databricks,
  Sarvam AI, Observe.AI, Meesho, CRED and more), with
  India-city location matching. Also use it to add a company to the tracked list
  (discover) or read one posting's full description. Trigger phrases: company
  careers page, jobs at <company>, track company, direct employer jobs, ATS
  search, Greenhouse / Lever / Ashby / Workday jobs, "is <company> hiring in India",
  "<company> mein job hai kya".
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/ats-search/cli/src/cli.ts *)
---

# ATS Search Skill (direct employer boards)

This strategy is ported from **career-ops** ("Level 2 — ATS APIs"). Most tech
companies host their careers page on an applicant-tracking system (ATS) that
exposes a **public, unauthenticated JSON board API** for embedding. Reading that
API returns the company's **complete, live** list of openings in one response:
no aggregator lag, no stale search-engine hits, no bot walls. The trade-off is
that it only covers companies you track, listed in `companies.json`.

Zero runtime dependencies (`bun` + `fetch`). No auth or API keys.

**iCIMS** (Atlassian; added 2026-10-05) is read from the site's own `sitemap.xml`, which lists every live posting with its URL slug and `lastmod` but no location. Search title-filters the slug-derived title, drops postings whose `lastmod` is older than `--jobage` (lastmod is never earlier than the posting date, so this is safe), then fetches each survivor's page once and reads its schema.org `JobPosting` JSON-LD for the real title, locations, remote flag and `datePosted`. Add a company with `discover "<Company>" --icims https://<slug>.icims.com --write`. Check the host's `robots.txt` first: Some iCIMS sites set `Disallow: /`; skip those.

**Workday** (big MNCs and GCCs: Visa, Mastercard, PayPal, Wells Fargo, State Street, Salesforce, CrowdStrike, PwC, NVIDIA, Intel, Micron, HPE, Boeing, Amgen, F5, Fractal, Blue Yonder…) is supported through its public CXS endpoint. Its boards run to thousands of postings, capped at 2,000, so **`--location` is sent as Workday's server-side search text**. Always pass `-l India` or a city. Workday's text search is loose ("India" also matches "Indiana"), so the server-side search only narrows the board. The real location check happens client-side. Multi-city postings labelled "5 Locations" that pass the title filter get their actual city list from the posting (one request each) before the location filter runs. Location matching uses **whole words**, so Indiana and Indianapolis never count as India. Workday gives only relative ages ("Posted 5 Days Ago"). "Posted 30+ Days Ago" is dropped when `--jobage` ≤ 30, and every other undated posting passes. A full India search across about 50 companies takes about a minute.

**2026-11-27 expansion (101 → 146 companies):** every career-ops tracked company and ~180 India-hiring names were probed live; only boards with ≥1 India posting were kept, after spot-checking each one's postings (Lever `linkedin`, SmartRecruiters `whatfix`/`cars24` are junk boards, so they are not tracked). Workday URLs came from `site:myworkdayjobs.com` searches, never guessed. A full India search now takes ~2.5 min.

## Commands

### search

```bash
bun run .agents/skills/ats-search/cli/src/cli.ts search [flags]
```

- `--query, -q <list>`: comma-separated title keywords, and **any** one must match. Keywords of 2–3 letters (`AI`, `ML`, `SOC`, `SDE`) match **whole words** only, so "AI" won't fire inside "Maintenance" and "SOC" won't fire inside "Social".
- `--exclude, -x <list>`: title keywords that reject a posting (seniority, off-function).
- `--location, -l <text>`: whole-word match. `India` matches every major Indian city (Bengaluru/Bangalore, Hyderabad, Pune, Gurugram/Gurgaon, Noida, Chennai, Mumbai…) but never "Indiana".
- `--jobage <days>`: drops postings **dated** older than N days. Undated postings pass, following career-ops' "don't penalise missing data" rule.
- `--company, -c <name>`: one tracked company only.
- `--page`, `--limit, -n`, `--concurrency` (default 4, max 8; at 8, Workday tenants time out), `--with-description` (adds full JD text, which is verbose), `--all` (every match in one response; `tools/run_portals.py` uses it, because pages are 50 and a single call used to drop the rest), `--format json|table|plain`.

JSON: `{ meta: { count, page, total, companies, missingBoards[], errors[] }, results: [{ id, title, company, location, date, url, ats }] }`.
`id` is `<ats>:<slug>:<jobId>`, and `detail` accepts it. `missingBoards` lists tracked companies whose board now returns 404 (they changed ATS). Fix or disable those entries.

### detail

```bash
bun run .agents/skills/ats-search/cli/src/cli.ts detail <job url | id> --format plain
```

Accepts Greenhouse (`job-boards.greenhouse.io/<slug>/jobs/<id>`), Lever, Ashby, SmartRecruiters, Workday (`<tenant>.wdN.myworkdayjobs.com/<site>/job/...`) and iCIMS (`<slug>.icims.com/jobs/<id>/...`) URLs, or a search `id`. A closed Workday posting answers 403 and is reported as `NOT_FOUND`. Returns the full description plus employment type, workplace type and compensation when the ATS provides them. Branded URLs (e.g. `mongodb.com/careers/job/?gh_jid=…`) are not parsed, so use the search `id` for those.

### discover

For **Workday**, pass the careers URL, because a Workday board can't be derived from a name. Find it with a web search like `site:myworkdayjobs.com <Company> India`, then run `discover "<Company>" --workday https://<tenant>.wdN.myworkdayjobs.com/<site> --write`. Never guess the site name (career-ops rule). Dell and Qualcomm answered 400/404 to the CXS API during setup and are not tracked.


```bash
bun run .agents/skills/ats-search/cli/src/cli.ts discover "Company A" "Company B" [--slug s] [--vendors gh,lever,ashby,sr] [--write] [--format table]
```

Probes each vendor with slug guesses (`arcticwolf`, `arctic-wolf`, `arctic`). A company **resolves only when a board exists and lists ≥1 job**, and it reports `jobCount` and `indiaCount`. **Preview by default**, and `--write` appends to `companies.json`. Use `--slug` for non-obvious slugs (Glean is `gleanwork`).
SmartRecruiters answers 200 with an empty board for *any* name, so an "empty" SmartRecruiters result means nothing.
**Oracle Recruiting Cloud, Eightfold and amazon.jobs** (added 2026-10-06) have no `discover` probe. Add them by hand to `companies.json`:
- Oracle: `{"ats":"oracle","slug":"<host>.oraclecloud.com","site":"CX_…"}`. Read the host and siteNumber from a posting URL, `/hcmUI/CandidateExperience/en/sites/<site>/job/<id>`. Tracked: JPMorgan Chase (CX_1001), EXL and American Express (CX_1).
- Eightfold: `{"ats":"eightfold","slug":"apply.careers.microsoft.com","site":"microsoft.com"}`. robots.txt allows `/api/pcsx`.
- Amazon: `{"ats":"amazon","slug":"amazon"}`, which reads `/en/search.json` (robots.txt allows it). `-l India` becomes `normalized_country_code[]=IND`.

These three pass `--location` to the server, as Workday does. Each paginates (25, 10 and 100 per page) and is re-checked client-side.

Companies on **Phenom, SuccessFactors or a custom careers site** (Postman, PhonePe, Flipkart, Uber, Google, Meta, SAP, Two Sigma, Citadel, DE Shaw…) can't be tracked here. Cover them with LinkedIn, Weekday or email alerts. Razorpay is on Greenhouse (`razorpaysoftwareprivatelimited`) and Cisco is on Workday, and both are now tracked.

### companies

`bun run .agents/skills/ats-search/cli/src/cli.ts companies --format table` lists what's tracked.

## Usage examples

```bash
# Early-career security / AI / backend roles in India, last 30 days
bun run .agents/skills/ats-search/cli/src/cli.ts search -q "security,SecOps,SOC,AI,LLM,GenAI,software engineer,backend,SDE,associate" -x "Senior,Sr.,Staff,Lead,Principal,Manager,Director,Architect,Intern,Sales,Account" -l India --jobage 30 --format table

# Everything Glean has open in India
bun run .agents/skills/ats-search/cli/src/cli.ts search -c Glean -l India --format table

# Track new companies
bun run .agents/skills/ats-search/cli/src/cli.ts discover "Sarvam AI" "Zscaler" --format table
bun run .agents/skills/ats-search/cli/src/cli.ts discover "Sarvam AI" "Zscaler" --write
```

## Notes

- Keep volume modest. It's one request per tracked company per search (SmartRecruiters pages at 100), with 4 in parallel.
- Greenhouse `date` is `first_published` when present, otherwise `updated_at`, so it may read as "recent" when an old posting was edited. Lever uses `createdAt`, Ashby `publishedAt` and SmartRecruiters `releasedDate`.
- Title and exclude matching is intentionally simple. `/scrape` still does the real relevance check.
- Endpoint reference: `url-reference.md`.
