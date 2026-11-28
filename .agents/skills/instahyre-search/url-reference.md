# Instahyre - endpoint reference

Recon date: 2026-09-27. Update this file when Instahyre changes its API.

## Access

- `robots.txt` (`User-agent: *`) has no Disallow lines, only a Sitemap.
- `https://www.instahyre.com/search-jobs/...` and the public job pages (`/job-<id>-<slug>/`) return **403 with a Cloudflare "Just a moment..." challenge** to non-browser clients.
- `/api/v1/job_search` returns **200 JSON** with an honest UA (`Mozilla/5.0 (compatible; instahyre-cli/1.0)`). No auth or cookies are needed.
- Rate limit: HTTP 429 after roughly 10–15 rapid requests.

## Search

`GET https://www.instahyre.com/api/v1/job_search`

| Param | Works | Notes |
|-------|-------|-------|
| `skills` | yes | Free-text keyword/skill search, loose per-word matching |
| `years` | yes | Candidate experience in years. e.g. `skills=python`: 4721 results → `years=1`: 268 |
| `offset` | yes | Pagination. Page size is fixed at 35 |
| `job_functions` | yes (numeric ids) | e.g. `10` = Backend Development, `9` = Data Science / ML, `8` = DevOps / Cloud, `1` = Full-Stack (ids from `meta.top_job_functions_count`). A string value → 400 |
| `limit` | **ignored** | Always 35 |
| `location`, `locations`, `city`, `location_names`, `locations[]` | **ignored** | Total unchanged, so the CLI filters client-side on `objects[].locations` |
| `company_size`, `job_type`, `experience`, `sort` | untested | Hit a 429 during recon |

Response:
```
meta: { offset, limit (35), total_count, next, previous,
        top_job_functions_count[{id,name,count}], top_locations_count[{location,count}],
        top_companies_count, company_size_count, job_type_counts, job_experience_levels }
objects[]: {
  id (int), title, candidate_title, locations ("Bangalore,Hyderabad" comma string),
  public_url ("https://www.instahyre.com/job-<id>-<slug>/"), keywords [string],
  accept_outstation (bool), resource_uri,
  employer: { id, company_name, company_tagline, company_founded, employee_count,
              instahyre_note, profile_image_src }
}
```
**No date field** and **no description** on search objects.

## Detail

`GET https://www.instahyre.com/api/v1/job_search/<id>` returns the same object shape as a search result (200), and 404 when the id is unknown. It has no description, no date and no deadline.

Tried without success (404): `/api/v1/job/<id>`, `/candidate_opportunity/<id>`, `/opportunity/<id>`, `/public_job/<id>`, `/job_details/<id>`.

The full description lives only on `public_url`, which sits behind the Cloudflare challenge.
