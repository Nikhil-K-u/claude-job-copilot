# ATS public board APIs - reference

Recon 2026-09-27, ported from career-ops `providers/{greenhouse,lever,ashby,smartrecruiters}.mjs` and verified live.

| ATS | List endpoint | Detail | Key fields |
|-----|---------------|--------|------------|
| Greenhouse | `GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` | `GET .../boards/{slug}/jobs/{id}` | `jobs[]`: `id`, `title`, `absolute_url` (often the branded careers URL), `location.name`, `first_published`, `updated_at`, `content` (**double HTML-encoded**) |
| Lever | `GET https://api.lever.co/v0/postings/{slug}?mode=json` (EU: `api.eu.lever.co`) | `GET .../postings/{slug}/{id}` | root array: `id`, `text`, `hostedUrl`, `categories.{location,allLocations,commitment,team}`, `createdAt` (ms), `descriptionPlain`, `lists[]`, `additionalPlain`, `workplaceType` |
| Ashby | `GET https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true` | no single-job endpoint, so search the board by `id` | `jobs[]`: `id`, `title`, `jobUrl`, `location`, `secondaryLocations[].location`, `publishedAt`, `descriptionPlain`/`descriptionHtml`, `employmentType`, `workplaceType`, `compensation.compensationTierSummary` |
| SmartRecruiters | `GET https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset=N` | `GET .../postings/{id}` returns `jobAd.sections.{companyDescription,jobDescription,qualifications,additionalInformation}.text` | `content[]`: `id`, `name`, `location.{city,region,country,remote,fullLocation}`, `releasedDate`, `totalFound`. Public URL: `https://jobs.smartrecruiters.com/{slug}/{id}` |

Behaviour notes:
- An unknown Greenhouse/Lever/Ashby slug returns **404** (`null`, meaning "no board").
- SmartRecruiters returns **200 with `content: []`** for any slug, so non-existence can't be detected.
- These APIs exist for public embedding. No robots.txt gating applies to `boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com` or `api.smartrecruiters.com` job-board reads.

## Workday (CXS)

- List: `POST https://{tenant}.{instance}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` with body `{"appliedFacets":{},"limit":20,"offset":N,"searchText":"India"}`. The response has `total` (**first page only**; later pages report 0) and `jobPostings[]` with `title`, `externalPath`, `locationsText` ("India, Bengaluru" or "5 Locations"), `postedOn` ("Posted Today" / "Posted Yesterday" / "Posted N Days Ago" / "Posted 30+ Days Ago") and `bulletFields[]` (req id).
- `total` is clamped at 2000 on large tenants, and offsets past it replay page 0, so stop on repeats. `searchText` matches location text too, which is how India filtering stays cheap (NVIDIA: 2000 → 274 with "India").
- Detail: `GET .../wday/cxs/{tenant}/{site}{externalPath}` returns `jobPostingInfo` with `title`, `jobDescription` (HTML), `location`, `additionalLocations[]`, `startDate` (exact date), `timeType`, `jobReqId`, `externalUrl`, `canApply`. A closed posting returns **403**.
- Public page: `https://{tenant}.{instance}.myworkdayjobs.com/{site}{externalPath}` (optionally with a `/en-US` locale segment).
- Sites are tenant-specific (`NVIDIAExternalCareerSite`, `External_Career_Site`, `Visa`, `jobs`...). Take them from the real careers URL and never guess.

Unsupported (need browser/tenant hints; career-ops has providers for some): Phenom, SuccessFactors, iCIMS, Eightfold, custom sites.
