# Weekday - endpoint reference

Recon date: 2026-09-27. Update this file when Weekday changes its site.

## Access

- `https://jobs.weekday.works/robots.txt`: `User-agent: *` disallows only account and action routes (`/profile`, `/applied`, `/*/accept`, `/*/reject`, ...). The comment says "keep the job page (/[canonicalId]) crawlable". No AI-agent blocks.
- `https://www.weekday.works/robots.txt`: `Allow: /`, `Crawl-delay: 1`. It blocks only SEO scrapers (SemrushBot, MJ12bot, ...) and disallows `/drops/` and `/searches/`.
- **Job-list API is auth-only:** `POST https://prod4.weekday.technology/jds/fetchJds` (body `{filters, offset, pageSize, sortType}`) returns `401 {"error":"cannot make this api call"}` without a session. `/jds/fetchAllActiveJds` needs an `encryptedPublicIdentifier`. Both are unusable, so the CLI uses sitemaps.
- The jobs home page (`/`) renders client-side, with empty `pageProps`.

## Sitemaps (search)

- Index: `GET https://jobs.weekday.works/sitemap.xml` returns a `<sitemapindex>` with about 39 `<loc>` entries: `https://jobs.weekday.works/sitemaps/jobs/<category>-<n>.xml`.
- Categories seen: software_engineering (0,1), data_ml_ai, other_unclassified (0,1), sales (0,1), marketing_comms, operations_strategy, finance_accounting, design_creative, product_management, program_project_management, customer_success_support, human_resources, legal_compliance, internal, and about 20 non-tech ones.
- Each file: `<urlset><url><loc>…</loc><lastmod>ISO-8601</lastmod></url>…` with up to 10,000 URLs (~1.4 MB).
- Job URL shapes: `https://jobs.weekday.works/<title-slug>-at-<company-slug>-wkdy<10 chars>`, or a bare `https://jobs.weekday.works/wkdy<10 chars>` (no keywords).
- Slugs are **double-percent-encoded** in the sitemap (`c%2523` = `c#`, `%25E2%2580%2593` = `–`, `%25C2%25AE` = `®`). The CLI decodes repeatedly until the text stops changing, for matching and titles only. Job URLs and ids stay exactly as listed, because the server expects that form.
- A bare `/wkdy<id>` does **not** resolve for a job whose canonical URL has a slug (NOT_FOUND). Always use the full slug.

## Job page (detail)

`GET https://jobs.weekday.works/<canonicalId>` is server-rendered (Next.js, page `/[canonicalId]`).

1. `<script id="__NEXT_DATA__">` → `props.pageProps`:
   - `expired` (bool), `activeJob`, `canonicalId`, `similarJobs`
   - `jobDetails`: `jobTitle`, `companyName`, `locationList[]` (e.g. "Bengaluru, Karnataka, India"), `employmentType`, `minimumExperience`, `minimumSalary`, `maximumSalary`, `salaryCurrencyCode`, `addedOn` (ISO), `updatedOn`, `aboutRole` (HTML description), `mustHaveSkills[]`, `goodToHaveSkills[]`, `careersPageLink` (often a LinkedIn job URL), `directJobLink`, `isExternalJob`, `companyWebsite`, `companyProfile`, `jdUid`
2. `<script type="application/ld+json">` blocks: a schema.org `JobPosting` (`title`, `datePosted`, `employmentType`, `hiringOrganization.name`, `jobLocation[].address.addressRegion`, `description`, optional `validThrough`), plus `BreadcrumbList`, an `ItemList` of similar jobs, `Organization` and `WebSite`.

The CLI prefers `jobDetails` and falls back to the JobPosting for description, date and deadline.
