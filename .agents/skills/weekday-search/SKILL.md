---
name: weekday-search
version: 1.0.0
description: >
  Use this skill to search live startup and tech job listings on Weekday
  (jobs.weekday.works), a Y Combinator-backed Indian hiring platform that curates
  roles from startups and product companies, mostly in India (Bengaluru,
  Hyderabad, Pune, Gurugram, Chennai, Mumbai, remote). It also looks up a specific
  Weekday posting with its full description. Trigger phrases: Weekday jobs,
  startup jobs India, tech jobs in Bangalore / Hyderabad, job openings India,
  vacancies India, "naukri chahiye", "koi job hai", "are there any <role> jobs on
  Weekday".
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/weekday-search/cli/src/cli.ts *)
---

# Weekday Search Skill

Search live job listings on **[Weekday](https://jobs.weekday.works)**, a curated
job platform for Indian startup and tech roles. No authentication, no API key,
and **zero runtime dependencies**: it runs with just `bun`.

**How it works:** Weekday's job-list API requires a signed-in candidate session
(HTTP 401), so the CLI searches Weekday's **public sitemaps** instead. They list
every live job URL (`<title>-at-<company>-wkdy<id>`) with a last-modified date.
It matches your keywords against the URLs, then fetches each hit's public job
page for the exact title, company, location and posting date. `robots.txt`
allows both.

## ⚠️ Personal use only

Keep volume low. Job pages are fetched **1 second apart** (Weekday's robots.txt
sets `Crawl-delay: 1`), and sitemaps are cached for 6 hours in the OS temp dir,
so repeated searches don't re-download them. Don't use it commercially or for
bulk collection.

## Commands

### Search job listings

```bash
bun run .agents/skills/weekday-search/cli/src/cli.ts search -q "<keywords>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>`: every word must match a word in the job URL (the title plus company slug), as a prefix match. Because company names are part of the URL, "security engineer" also matches "Machine Learning Engineer at *Saikor Security* Training". Pre-filter titles.
- `--location <city>` / `-l <city>`: filters on each job page's location list. Bengaluru/Bangalore and Gurugram/Gurgaon are aliases, and `Remote` matches remote or anywhere.
- `--jobage <days>`: only jobs whose sitemap `lastmod` is within N days. `lastmod` is the date Weekday added or updated the listing, which is close to the posting date.
- `--category <list>` / `-c <list>`: sitemap categories, comma-separated. The default is `software_engineering,data_ml_ai`. Pass `all` to include sales, marketing, operations and the rest (slower: about 39 sitemaps).
- `--page <n>`: 1-indexed page of **20 candidates**, newest first. Each candidate costs one job-page fetch (about 1–2s).
- `--limit <n>` / `-n <n>`: cap on results emitted. It stops fetching once reached.
- `--no-enrich`: fast discovery pass with no job-page fetches. Title and company are guessed from the URL, and location is null. It can't be combined with `--location`.
- `--format json|table|plain`: default `json`.

Expired postings (`expired: true` on the page) are dropped during enrichment.
Slug-less URLs (`/wkdy<id>` only) carry no keywords, so a keyword search skips them.

### Fetch job detail

```bash
bun run .agents/skills/weekday-search/cli/src/cli.ts detail <slug|url> [--format json|plain]
```

`id` is the job's URL slug from search results (e.g. `information-security-engineer-at-bureau-wkdy23z5lk`).
It returns the full description (HTML converted to text), employment type, minimum experience,
salary, deadline (when present), must-have skills and the original apply/source link.
Many Weekday listings mirror a LinkedIn or careers-page posting, so the apply link often points there.

## Usage examples

```bash
# Security engineering roles added in the last 14 days, anywhere in India
bun run .agents/skills/weekday-search/cli/src/cli.ts search -q "security engineer" --jobage 14 --limit 10 --format table

# SOC analyst roles, quick scan with no page fetches
bun run .agents/skills/weekday-search/cli/src/cli.ts search -q "soc analyst" --no-enrich --format table

# GenAI roles in Hyderabad
bun run .agents/skills/weekday-search/cli/src/cli.ts search -q "genai" -l "Hyderabad" --jobage 14 --format table

# Associate / junior backend roles in Bengaluru
bun run .agents/skills/weekday-search/cli/src/cli.ts search -q "associate software engineer" -l "Bengaluru" --format table

# Full description of one posting
bun run .agents/skills/weekday-search/cli/src/cli.ts detail information-security-engineer-at-bureau-wkdy23z5lk --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default: `{ meta: { count, page, total }, results: [{ id, title, company, location, date, url, active }] }` |
| `table` | Quick human-readable scanning (slug id printed under each row) |
| `plain` | Reading a single job's detail |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the process exits with code `1`.

## Notes

- `meta.total` counts the keyword and date matches **before** enrichment. Results can come back below `--limit` when candidates on the page are expired or outside `--location`, so raise `--page` for more.
- The first search in a session downloads about 3 MB of sitemaps (default categories). Later searches read from the 6h cache.
- Endpoint details are in `url-reference.md`.
