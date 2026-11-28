---
name: instahyre-search
version: 1.0.0
description: >
  Use this skill to search live tech job listings in India on Instahyre
  (instahyre.com), a curated Indian job portal for software, data, AI/ML,
  security, DevOps and product roles at product companies and startups, or to
  look up a specific Instahyre posting. Covers Bengaluru, Hyderabad, Pune,
  Gurugram, Noida, Chennai, Mumbai and work-from-home roles. Trigger phrases:
  find jobs in India, Instahyre jobs, tech jobs in Bangalore / Hyderabad / Pune,
  naukri alternative, job openings India, vacancies India, "koi job hai",
  "naukri dhundho", "are there any <tech role> jobs in <Indian city>".
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/instahyre-search/cli/src/cli.ts *)
---

# Instahyre Search Skill

Search live tech job listings from **[Instahyre](https://www.instahyre.com)**, an
Indian job portal focused on software, data, AI/ML, security and product roles.
Uses the public JSON API behind Instahyre's own search page. No authentication,
no API key, and **zero runtime dependencies** — it runs with just `bun`.

## ⚠️ Personal use only

`robots.txt` places no restrictions on automated access, but this is still an
undocumented internal API. **Keep volume low** (a few searches per run). The API
returns HTTP 429 after a short burst of requests, and the CLI backs off and
retries. Don't use it commercially or for bulk data collection.

## When to use this skill

- Search Indian tech roles by skill or keyword, optionally filtered by city
- Filter by the candidate's years of experience (`--years`)
- Look up one posting's structured record by id or URL

## Commands

### Search job listings

```bash
bun run .agents/skills/instahyre-search/cli/src/cli.ts search -q "<keywords>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>`: keyword/skill search (maps to the API's `skills` parameter). **Use specific terms** like `"siem"`, `"langchain"`, `"soc analyst"` or `"application security"`. The matching is loose per word, so a generic word like "engineer" pulls in unrelated roles (CNC, AutoCAD) further down the list. Always pre-filter results by title.
- `--location <city>` / `-l <city>`: city filter, **applied client-side** to the returned page, because the API ignores every location parameter. `Bengaluru`/`Bangalore` and `Gurugram`/`Gurgaon` are aliases, and `Remote` matches "Work From Home". Filtering can leave a page with few or no results; raise `--page` to see more.
- `--years <n>`: years of experience. Returns roles open to a candidate at that level (e.g. `--years 1` for early-career).
- `--page <n>`: 1-indexed page. The page size is fixed at **35** by the API.
- `--limit <n>` / `-n <n>`: cap on results emitted (client-side).
- `--format json|table|plain`: default `json`.
- **No `--jobage`**: the API returns **no posting dates**, so every result has `date: null`. `/scrape` cannot scope this portal to the last 14 days; rely on `seen_jobs.json` dedup instead. Passing `--jobage` exits 1 with `UNKNOWN_FLAG`.

### Fetch job detail

```bash
bun run .agents/skills/instahyre-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

Returns the structured API record: title, company, locations, skill tags, company
tagline, size and "about" note, and whether outstation candidates are accepted.
**The full job description is not available.** Instahyre's public job pages are
behind a Cloudflare challenge, so `description` holds the skill tags plus the
company note, and the posting URL is included for a human to open in a browser.

## Usage examples

```bash
# Early-career security roles anywhere in India
bun run .agents/skills/instahyre-search/cli/src/cli.ts search -q "security engineer" --years 1 --format table

# SOC / SIEM roles in Hyderabad
bun run .agents/skills/instahyre-search/cli/src/cli.ts search -q "siem" -l "Hyderabad" --format table

# GenAI roles using LangChain in Bengaluru
bun run .agents/skills/instahyre-search/cli/src/cli.ts search -q "langchain" -l "Bengaluru" --years 1 --format table

# Remote (work-from-home) Java backend roles
bun run .agents/skills/instahyre-search/cli/src/cli.ts search -q "java" -l "Remote" --format table

# One posting's record
bun run .agents/skills/instahyre-search/cli/src/cli.ts detail 433344 --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default: programmatic use. `{ meta: { count, page, total }, results: [{ id, title, company, location, date (always null), url, keywords }] }` |
| `table` | Quick human-readable scanning |
| `plain` | Reading a single job's detail, or a search with skill tags |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the process exits with code `1`.

## Notes

- **No dates:** the API returns neither posting dates nor deadlines. Results are relevance-ordered.
- **No full description:** see `detail` above. For a serious application, open the posting URL in a browser or ask the user to paste the description.
- **Location is client-side:** `meta.total` is the API's total for the keyword and experience filter, **before** the location filter.
- **Rate limits:** the API returns 429 after roughly 10–15 rapid requests. The CLI retries with exponential backoff (1s → 16s, up to 6 retries).
- Endpoint details and field paths are in `url-reference.md`.
