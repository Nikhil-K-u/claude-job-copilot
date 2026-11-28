// Data source: the PUBLIC job-board APIs that applicant-tracking systems expose
// for companies to embed their careers pages. They are meant to be read, need
// no auth, and return the live board in one structured response - real-time,
// unlike aggregators or search-engine indexes. Strategy ported from career-ops
// (modes/scan.md "Level 2 - ATS APIs"; providers/*.mjs).
//
//   greenhouse       GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
//   lever            GET https://api.lever.co/v0/postings/{slug}?mode=json
//   ashby            GET https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true
//   smartrecruiters  GET https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset=N
//   workday          POST https://{tenant}.{instance}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs
//                    body {appliedFacets:{}, limit:20, offset, searchText}; detail = GET cxs/{tenant}/{site}{externalPath}
//   icims            GET https://{slug}.icims.com/sitemap.xml (every live posting + lastmod; robots.txt allows /jobs/)
//                    detail = GET https://{slug}.icims.com/jobs/{id}/x/job?in_iframe=1 -> schema.org JobPosting JSON-LD

import { readFileSync, writeFileSync } from "fs"
import { join } from "path"

export type Ats = "greenhouse" | "lever" | "ashby" | "smartrecruiters" | "workday" | "icims" | "oracle" | "eightfold" | "amazon"
/** Vendors resolvable from a company NAME. Workday and iCIMS need a careers-URL hint. */
export const ATS_LIST: Ats[] = ["greenhouse", "lever", "ashby", "smartrecruiters"]
export const ALL_ATS: Ats[] = [...ATS_LIST, "workday", "icims", "oracle", "eightfold", "amazon"]

export interface Company {
  name: string
  ats: Ats
  slug: string
  /** Workday only: "wd5" etc. */
  instance?: string
  /** Workday only: the careers site name, e.g. "NVIDIAExternalCareerSite".
   *  Oracle: the siteNumber ("CX_1001"); slug is then the HCM host ("jpmc.fa.oraclecloud.com").
   *  Eightfold: the company domain ("microsoft.com"); slug is then the careers host. */
  site?: string
  enabled?: boolean
  notes?: string
}

export const COMPANIES_FILE = join(import.meta.dir, "..", "..", "companies.json")

export function loadCompanies(file = COMPANIES_FILE): Company[] {
  const raw = JSON.parse(readFileSync(file, "utf8")) as { companies?: Company[] }
  return (raw.companies ?? []).filter((c) => c && c.name && c.slug && ALL_ATS.includes(c.ats) && (c.ats !== "workday" || (c.instance && c.site)) && (!["oracle", "eightfold"].includes(c.ats) || !!c.site))
}

export function saveCompanies(companies: Company[], file = COMPANIES_FILE): void {
  const raw = JSON.parse(readFileSync(file, "utf8")) as Record<string, unknown>
  raw.companies = companies
  writeFileSync(file, JSON.stringify(raw, null, 2) + "\n")
}

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; ats-search-cli/1.0)"
export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** GET (or POST with a JSON body) with exponential backoff + jitter on 429/5xx. Returns null on 404/400 (board does not exist). */
export async function jsonFetch(url: string, body?: unknown): Promise<unknown | null> {
  const maxRetries = 5
  let delay = 800
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const res = await fetch(url, {
      method: body === undefined ? "GET" : "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
      headers: { "User-Agent": UA, Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      redirect: "follow",
      signal: AbortSignal.timeout(30000),
    })
    if (res.status === 429 || res.status >= 500) {
      if (attempt === maxRetries) throw new Error(`Request failed: ${res.status} ${res.statusText} (${url})`)
      await sleep(delay + Math.floor(Math.random() * 600))
      delay = Math.min(delay * 2, 10000)
      continue
    }
    if (res.status === 404 || res.status === 400) return null
    if (!res.ok) throw new Error(`Request failed: ${res.status} ${res.statusText} (${url})`)
    return res.json()
  }
  throw new Error("Request failed after max retries")
}

/** Text GET (HTML/XML) with the same backoff as jsonFetch. Returns null on 404/400/410. */
export async function textFetch(url: string): Promise<string | null> {
  let delay = 800
  for (let attempt = 0; attempt <= 5; attempt++) {
    const res = await fetch(url, { headers: { "User-Agent": UA, Accept: "text/html,application/xml" }, redirect: "follow", signal: AbortSignal.timeout(30000) })
    if (res.status === 429 || res.status >= 500) {
      if (attempt === 5) throw new Error(`Request failed: ${res.status} ${res.statusText} (${url})`)
      await sleep(delay + Math.floor(Math.random() * 600))
      delay = Math.min(delay * 2, 10000)
      continue
    }
    if (res.status === 404 || res.status === 400 || res.status === 410) return null
    if (!res.ok) throw new Error(`Request failed: ${res.status} ${res.statusText} (${url})`)
    return res.text()
  }
  throw new Error("Request failed after max retries")
}

export interface JobCard {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  ats: Ats
  description?: string | null
  /** Workday's relative age label ("Posted 30+ Days Ago") when no exact date exists */
  postedLabel?: string | null
}

type Raw = Record<string, any>
const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null)
const isoDay = (v: unknown): string | null => {
  if (typeof v === "number") return new Date(v).toISOString().slice(0, 10)
  const s = str(v)
  if (!s) return null
  const t = Date.parse(s)
  return Number.isNaN(t) ? null : new Date(t).toISOString().slice(0, 10)
}

function numericEntity(cp: number): string {
  return cp >= 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : ""
}
export function htmlToText(html: string): string {
  return html
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&") // Greenhouse double-encodes
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|h[1-6]|li|ul|ol|tr)>/gi, "\n")
    .replace(/<li[^>]*>/gi, "- ")
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&nbsp;/g, " ")
    .replace(/&#(\d+);/g, (_, d) => numericEntity(parseInt(d, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, h) => numericEntity(parseInt(h, 16)))
    .replace(/[ \t]+/g, " ").replace(/ *\n */g, "\n").replace(/\n{3,}/g, "\n\n").trim()
}

// ---------------------------------------------------------------- normalizers
// Each takes one raw API object and returns a card, or null if unusable. They
// run per-object inside try/catch so one malformed posting cannot sink a board.

export function fromGreenhouse(j: Raw, c: Company): JobCard | null {
  const title = str(j.title)
  if (!title || j.id == null) return null
  return {
    id: `greenhouse:${c.slug}:${j.id}`,
    title,
    company: c.name,
    location: str(j.location?.name),
    date: isoDay(j.first_published) ?? isoDay(j.updated_at),
    url: str(j.absolute_url) ?? `https://job-boards.greenhouse.io/${c.slug}/jobs/${j.id}`,
    ats: "greenhouse",
    description: typeof j.content === "string" ? htmlToText(j.content) : null,
  }
}

export function fromLever(j: Raw, c: Company): JobCard | null {
  const title = str(j.text)
  if (!title || !j.id) return null
  const locs = [str(j.categories?.location), ...(Array.isArray(j.categories?.allLocations) ? j.categories.allLocations.map(str) : [])]
  const location = [...new Set(locs.filter(Boolean))].join("; ") || null
  return {
    id: `lever:${c.slug}:${j.id}`,
    title,
    company: c.name,
    location,
    date: isoDay(j.createdAt),
    url: str(j.hostedUrl) ?? `https://jobs.lever.co/${c.slug}/${j.id}`,
    ats: "lever",
    description: str(j.descriptionPlain),
  }
}

export function fromAshby(j: Raw, c: Company): JobCard | null {
  const title = str(j.title)
  if (!title || !j.id) return null
  const locs = [str(j.location), ...(Array.isArray(j.secondaryLocations) ? j.secondaryLocations.map((s: Raw) => str(s?.location)) : [])]
  const location = [...new Set(locs.filter(Boolean))].join("; ") || null
  return {
    id: `ashby:${c.slug}:${j.id}`,
    title,
    company: c.name,
    location,
    date: isoDay(j.publishedAt),
    url: str(j.jobUrl) ?? `https://jobs.ashbyhq.com/${c.slug}/${j.id}`,
    ats: "ashby",
    description: str(j.descriptionPlain) ?? (typeof j.descriptionHtml === "string" ? htmlToText(j.descriptionHtml) : null),
  }
}

export function fromSmartRecruiters(j: Raw, c: Company): JobCard | null {
  const title = str(j.name)
  if (!title || !j.id) return null
  const l = j.location ?? {}
  const parts = str(l.fullLocation) ? [str(l.fullLocation)] : [str(l.city), str(l.region), str(l.country)?.toUpperCase() === "IN" ? "India" : str(l.country)]
  let location = parts.filter(Boolean).join(", ") || null
  if (l.remote === true) location = location ? `${location} (Remote)` : "Remote"
  return {
    id: `smartrecruiters:${c.slug}:${j.id}`,
    title,
    company: c.name,
    location,
    date: isoDay(j.releasedDate),
    url: `https://jobs.smartrecruiters.com/${c.slug}/${j.id}`,
    ats: "smartrecruiters",
    description: null,
  }
}

function safeMap(items: unknown, fn: (j: Raw) => JobCard | null): JobCard[] {
  const out: JobCard[] = []
  for (const j of Array.isArray(items) ? (items as Raw[]) : []) {
    try {
      const card = fn(j)
      if (card) out.push(card)
    } catch {
      // skip one malformed posting
    }
  }
  return out
}

// ---------------------------------------------------------------- workday

export function workdayOrigin(c: Company): string {
  return `https://${c.slug}.${c.instance}.myworkdayjobs.com`
}

/** "Posted Today" -> 0, "Posted Yesterday" -> 1, "Posted 5 Days Ago" -> 5, "Posted 30+ Days Ago" -> null (unbounded). */
export function workdayAgeDays(label: unknown): number | null {
  const s = typeof label === "string" ? label.toLowerCase() : ""
  if (s.includes("today")) return 0
  if (s.includes("yesterday")) return 1
  const m = s.match(/(\d+)\+?\s*day/)
  if (!m || s.includes("+")) return null
  return parseInt(m[1], 10)
}

export function fromWorkday(j: Raw, c: Company, locationHint?: string): JobCard | null {
  const title = str(j.title)
  const path = str(j.externalPath)
  if (!title || !path) return null
  // Multi-city postings only say "5 Locations". Never assume the server-side search matched the
  // wanted place: Workday's text search for "India" also hits "Indiana". Callers that filter by
  // location resolve these through resolveWorkdayLocations().
  let location = str(j.locationsText)
  void locationHint
  if (!location) {
    const m = path.match(/\/job\/([^/]+)\//)
    location = m ? m[1].replace(/-/g, " ") : null
  }
  const age = workdayAgeDays(j.postedOn)
  return {
    id: `workday:${c.slug}.${c.instance}/${c.site}${path}`,
    title,
    company: c.name,
    location,
    date: age === null ? null : new Date(Date.now() - age * 86400000).toISOString().slice(0, 10),
    url: `${workdayOrigin(c)}/${c.site}${path}`,
    ats: "workday",
    description: null,
    postedLabel: str(j.postedOn),
  }
}

// ---------------------------------------------------------------- icims
// The sitemap lists every live posting with its URL slug and lastmod, but no location.
// Callers title-filter the slug-derived title first, then resolve survivors through
// resolveIcimsDetails() (one page GET each) for the real title, locations and datePosted.

/** "/jobs/27580/software-engineer/job" slug -> "software engineer"; iCIMS encodes "," as %2c and "+" as %2b. */
function icimsSlugTitle(slug: string): string {
  let s = slug
  try { s = decodeURIComponent(slug) } catch { /* keep raw */ }
  return s.replace(/-{2,}/g, "\u0000").replace(/-/g, " ").replace(/\u0000/g, " - ").replace(/\s+/g, " ").trim()
}

export function fromIcimsSitemap(xml: string, c: Company): JobCard[] {
  const out: JobCard[] = []
  const re = /<url>\s*<loc>([^<]+)<\/loc>(?:\s*<lastmod>([^<]+)<\/lastmod>)?/g
  for (const m of xml.matchAll(re)) {
    const loc = m[1].trim()
    const jm = loc.match(/\/jobs\/(\d+)\/([^/]+)\/job/)
    if (!jm) continue // /jobs/intro, search pages
    out.push({
      id: `icims:${c.slug}:${jm[1]}`,
      title: icimsSlugTitle(jm[2]),
      company: c.name,
      location: null,
      date: isoDay(m[2]),
      url: `https://${c.slug}.icims.com/jobs/${jm[1]}/${jm[2]}/job`,
      ats: "icims",
      description: null,
    })
  }
  return out
}

/** schema.org JobPosting from an iCIMS job page (in_iframe=1 skips the outer frame). */
export async function fetchIcimsPosting(slug: string, jobId: string): Promise<Raw | null> {
  const html = await textFetch(`https://${slug}.icims.com/jobs/${encodeURIComponent(jobId)}/job/job?in_iframe=1`)
  if (!html) return null
  for (const m of html.matchAll(/<script[^>]*application\/ld\+json[^>]*>([\s\S]*?)<\/script>/g)) {
    try {
      const d = JSON.parse(m[1])
      const list = Array.isArray(d) ? d : [d]
      const jp = list.find((x: Raw) => x && x["@type"] === "JobPosting")
      if (jp) return jp
    } catch { /* malformed block */ }
  }
  return null
}

export function icimsLocations(jp: Raw): string | null {
  const locs = (Array.isArray(jp.jobLocation) ? jp.jobLocation : [jp.jobLocation]).map((l: Raw) => {
    const a = l?.address ?? {}
    const country = str(a.addressCountry)?.toUpperCase() === "IN" ? "India" : str(a.addressCountry)
    return [str(a.addressLocality), country].filter((x) => x && x !== "UNAVAILABLE").join(", ")
  }).filter(Boolean)
  let location = [...new Set(locs)].join("; ") || null
  if (jp.jobLocationType === "TELECOMMUTE") location = location ? `${location} (Remote)` : "Remote"
  return location
}

/** Fill a sitemap card's real title, location, datePosted and description. Returns false when the posting is gone. */
export async function resolveIcimsDetails(card: JobCard): Promise<boolean> {
  const m = card.id.match(/^icims:([^:]+):(\d+)$/)
  if (!m) return true
  try {
    const jp = await fetchIcimsPosting(m[1], m[2])
    if (!jp) return false
    card.title = str(jp.title) ?? card.title
    card.location = icimsLocations(jp)
    card.date = isoDay(jp.datePosted) ?? card.date
    card.description = typeof jp.description === "string" ? htmlToText(jp.description) : null
    return true
  } catch {
    return true // transient - keep the sitemap card; the location filter then drops it
  }
}

/** Parse an iCIMS host: https://{slug}.icims.com[/jobs/{id}/...] */
export function parseIcimsUrl(url: string): { slug: string; jobId: string | null } | null {
  const m = url.trim().match(/^https?:\/\/([\w-]+)\.icims\.com(?:\/jobs\/(\d+))?/)
  return m ? { slug: m[1], jobId: m[2] ?? null } : null
}

/** Parse a Workday careers URL: https://{tenant}.{instance}.myworkdayjobs.com[/{locale}]/{site}[/job/...] */
export function parseWorkdayUrl(url: string): { tenant: string; instance: string; site: string; path: string | null } | null {
  const m = url.trim().match(/^https:\/\/([\w-]+)\.(wd[\w-]*)\.myworkdayjobs\.com\/(?:[a-z]{2}-[A-Z]{2}\/)?([^/?#]+)(\/job\/[^?#]+)?/)
  if (!m || m[3] === "wday") return null
  return { tenant: m[1], instance: m[2], site: m[3], path: m[4] ?? null }
}

// ------------------------------------------------- oracle / eightfold / amazon
// Oracle Recruiting Cloud (JPMorgan, EXL, American Express), Eightfold PCSX (Microsoft) and
// amazon.jobs each expose a public JSON search. Their boards run to thousands of postings, so
// like Workday the location is narrowed server-side and re-checked client-side.

export function fromOracle(j: Raw, c: Company): JobCard | null {
  const title = str(j.Title)
  const id = j.Id === undefined || j.Id === null ? null : String(j.Id)
  if (!title || !id) return null
  const extra = Array.isArray(j.secondaryLocations) ? j.secondaryLocations.map((l: Raw) => str(l?.Name)).filter(Boolean) : []
  const location = [str(j.PrimaryLocation), ...extra].filter(Boolean).join("; ") || null
  const desc = [j.ShortDescriptionStr, j.ExternalResponsibilitiesStr, j.ExternalQualificationsStr].map((v) => str(v)).filter(Boolean).join("\n")
  return {
    id: `oracle:${c.slug}/${c.site}/${id}`,
    title,
    company: c.name,
    location,
    date: isoDay(j.PostedDate),
    url: `https://${c.slug}/hcmUI/CandidateExperience/en/sites/${c.site}/job/${id}`,
    ats: "oracle",
    description: desc ? htmlToText(desc) : null,
  }
}

export function fromEightfold(j: Raw, c: Company): JobCard | null {
  const title = str(j.name)
  const path = str(j.positionUrl)
  if (!title || !path) return null
  const locs = Array.isArray(j.locations) ? j.locations.filter((l: unknown) => typeof l === "string") : []
  const ts = typeof j.postedTs === "number" ? j.postedTs * 1000 : null
  return {
    id: `eightfold:${c.slug}/${j.id}`,
    title,
    company: c.name,
    location: locs.join("; ") || null,
    date: ts ? new Date(ts).toISOString().slice(0, 10) : null,
    url: `https://${c.slug}${path}`,
    ats: "eightfold",
    description: null,
  }
}

const COUNTRY_NAMES: Record<string, string> = { IND: "India", USA: "United States", GBR: "United Kingdom", CAN: "Canada", DEU: "Germany", SGP: "Singapore" }

export function fromAmazon(j: Raw, c: Company): JobCard | null {
  const title = str(j.title)
  const path = str(j.job_path)
  if (!title || !path) return null
  const country = COUNTRY_NAMES[str(j.country_code) ?? ""] ?? null
  const loc = str(j.normalized_location) ?? str(j.location)
  const desc = [j.description, j.basic_qualifications, j.preferred_qualifications].map((v) => str(v)).filter(Boolean).join("\n")
  return {
    id: `amazon:${j.id_icims ?? j.id}`,
    title,
    company: c.name, // company_name is the legal entity ("ADCI - Karnataka"), not the brand
    location: [loc, country].filter(Boolean).join(", ") || null,
    date: isoDay(j.posted_date),
    url: `https://www.amazon.jobs${path}`,
    ats: "amazon",
    description: desc ? htmlToText(desc) : null,
  }
}

/** Country code for amazon.jobs' normalized_country_code filter, from a --location value. */
export function amazonCountry(location: string | undefined): string | null {
  if (!location) return null
  const l = location.toLowerCase()
  if (CITY_ALIASES.india.some((city) => l.includes(city))) return "IND"
  return null
}

export interface BoardOpts {
  /** Workday only: server-side search text (e.g. "India"). Other ATSes return the whole board. */
  searchText?: string
  locationHint?: string
  /** Workday only: page cap (20 postings/page). */
  maxPages?: number
}

/** Fetch a company's whole live board. Returns null when the board does not exist (404). */
export async function fetchBoard(c: Company, opts: BoardOpts = {}): Promise<JobCard[] | null> {
  const slug = encodeURIComponent(c.slug)
  switch (c.ats) {
    case "greenhouse": {
      const body = (await jsonFetch(`https://boards-api.greenhouse.io/v1/boards/${slug}/jobs?content=true`)) as Raw | null
      return body ? safeMap(body.jobs, (j) => fromGreenhouse(j, c)) : null
    }
    case "lever": {
      const body = await jsonFetch(`https://api.lever.co/v0/postings/${slug}?mode=json`)
      return body ? safeMap(body, (j) => fromLever(j, c)) : null
    }
    case "ashby": {
      const body = (await jsonFetch(`https://api.ashbyhq.com/posting-api/job-board/${slug}?includeCompensation=true`)) as Raw | null
      return body ? safeMap(body.jobs, (j) => fromAshby(j, c)) : null
    }
    case "smartrecruiters": {
      const out: JobCard[] = []
      for (let offset = 0, page = 0; page < 20; page++, offset += 100) {
        const body = (await jsonFetch(`https://api.smartrecruiters.com/v1/companies/${slug}/postings?limit=100&offset=${offset}`)) as Raw | null
        if (!body) return page === 0 ? null : out
        const content = Array.isArray(body.content) ? body.content : []
        out.push(...safeMap(content, (j) => fromSmartRecruiters(j, c)))
        if (content.length < 100 || out.length >= (body.totalFound ?? 0)) break
      }
      return out
    }
    case "workday": {
      const api = `${workdayOrigin(c)}/wday/cxs/${encodeURIComponent(c.slug)}/${encodeURIComponent(c.site ?? "")}/jobs`
      const out: JobCard[] = []
      const seen = new Set<string>()
      const maxPages = opts.maxPages ?? 25
      let total = 0 // Workday reports `total` on the first page only; later pages say 0.
      for (let page = 0, offset = 0; page < maxPages; page++, offset += 20) {
        const body = (await jsonFetch(api, { appliedFacets: {}, limit: 20, offset, searchText: opts.searchText ?? "" })) as Raw | null
        if (!body) return page === 0 ? null : out
        const posts = Array.isArray(body.jobPostings) ? body.jobPostings : []
        // Some tenants clamp `total` at 2000 and replay offset 0 beyond it - stop on repeats.
        const fresh = safeMap(posts, (j) => fromWorkday(j, c, opts.locationHint)).filter((j) => !seen.has(j.id))
        fresh.forEach((j) => seen.add(j.id))
        out.push(...fresh)
        if (page === 0) total = typeof body.total === "number" ? body.total : 0
        if (posts.length < 20 || fresh.length === 0 || (total > 0 && offset + 20 >= total)) break
        await sleep(250)
      }
      return out
    }
    case "icims": {
      const xml = await textFetch(`https://${c.slug}.icims.com/sitemap.xml`)
      return xml ? fromIcimsSitemap(xml, c) : null
    }
    case "oracle": {
      // findReqs pages at 25. `location` is Oracle's own place search; matchesLocation re-checks it.
      const out: JobCard[] = []
      const loc = opts.searchText ? `,location=${encodeURIComponent(opts.searchText)}` : ""
      for (let page = 0, offset = 0; page < (opts.maxPages ?? 40); page++, offset += 25) {
        const url = `https://${c.slug}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber=${encodeURIComponent(c.site ?? "")}${loc},limit=25,offset=${offset},sortBy=POSTING_DATES_DESC`
        const body = (await jsonFetch(url)) as Raw | null
        const item = body && Array.isArray(body.items) ? body.items[0] : null
        if (!item) return page === 0 ? null : out
        const reqs = Array.isArray(item.requisitionList) ? item.requisitionList : []
        out.push(...safeMap(reqs, (j) => fromOracle(j, c)))
        if (reqs.length < 25 || offset + 25 >= (item.TotalJobsCount ?? 0)) break
        await sleep(250)
      }
      return out
    }
    case "eightfold": {
      // PCSX pages at 10, newest first.
      const out: JobCard[] = []
      const loc = encodeURIComponent(opts.searchText ?? "")
      for (let page = 0, start = 0; page < (opts.maxPages ?? 60); page++, start += 10) {
        const body = (await jsonFetch(`https://${c.slug}/api/pcsx/search?domain=${encodeURIComponent(c.site ?? "")}&query=&location=${loc}&start=${start}&sort_by=timestamp`)) as Raw | null
        const data = body?.data as Raw | undefined
        if (!data) return page === 0 ? null : out
        const posts = Array.isArray(data.positions) ? data.positions : []
        out.push(...safeMap(posts, (j) => fromEightfold(j, c)))
        if (posts.length < 10 || start + 10 >= (data.count ?? 0)) break
        await sleep(250)
      }
      return out
    }
    case "amazon": {
      // search.json pages at 100, newest first; filtered by country code when --location names one.
      const out: JobCard[] = []
      const cc = amazonCountry(opts.searchText)
      const country = cc ? `&normalized_country_code%5B%5D=${cc}` : ""
      for (let page = 0, offset = 0; page < (opts.maxPages ?? 30); page++, offset += 100) {
        const body = (await jsonFetch(`https://www.amazon.jobs/en/search.json?result_limit=100&offset=${offset}&sort=recent${country}`)) as Raw | null
        if (!body) return page === 0 ? null : out
        const jobs = Array.isArray(body.jobs) ? body.jobs : []
        out.push(...safeMap(jobs, (j) => fromAmazon(j, c)))
        if (jobs.length < 100 || offset + 100 >= (body.hits ?? 0)) break
        await sleep(250)
      }
      return out
    }
  }
}

// -------------------------------------------------------------------- filters

const CITY_ALIASES: Record<string, string[]> = {
  india: ["india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "chennai", "gurugram", "gurgaon", "noida", "delhi", "kolkata", "ahmedabad", "kochi", "trivandrum", "thiruvananthapuram", "coimbatore", "jaipur", "indore", "chandigarh"],
  bengaluru: ["bangalore"], bangalore: ["bengaluru"], gurugram: ["gurgaon"], gurgaon: ["gurugram"],
  remote: ["remote", "anywhere", "work from home"],
}

const wordRe = (term: string) => new RegExp(`(^|[^a-z])${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^a-z]|$)`, "i")

/** Whole-word, case-insensitive match; "India" also matches any major Indian city. Whole words
 *  matter: a substring match would count "Indiana" and "Indianapolis" as India. */
export function matchesLocation(location: string | null, want: string): boolean {
  const have = location ?? ""
  if (!have.trim()) return false
  const w = want.toLowerCase().trim()
  return [w, ...(CITY_ALIASES[w] ?? [])].some((t) => wordRe(t).test(have))
}

/** "6 Locations"-style Workday label that hides the actual cities. */
export const isMultiLocationLabel = (loc: string | null): boolean => !!loc && /^\d+ Locations?$/i.test(loc.trim())

/** Replace a Workday "N Locations" label with the posting's real location list (one detail GET). */
export async function resolveWorkdayLocations(card: JobCard): Promise<string | null> {
  const m = card.id.match(/^workday:([\w-]+)\.(wd[\w-]*)\/([^/]+)(\/job\/.+)$/)
  if (!m) return card.location
  const [, tenant, instance, site, path] = m
  try {
    const d = (await jsonFetch(`https://${tenant}.${instance}.myworkdayjobs.com/wday/cxs/${tenant}/${encodeURIComponent(site)}${path}`)) as Raw | null
    const i = d?.jobPostingInfo
    const locs = [str(i?.location), ...(Array.isArray(i?.additionalLocations) ? i.additionalLocations.map(str) : [])].filter(Boolean)
    return locs.length ? locs.join("; ") : card.location
  } catch {
    return card.location // closed (403) or transient - keep the label; the filter then drops it
  }
}

/** Compile a keyword like career-ops' title_filter: 2-3 letter keywords ("AI", "SOC") match whole words only. */
export function keywordMatcher(kw: string): (title: string) => boolean {
  const k = kw.trim().toLowerCase()
  if (!k) return () => false
  if (k.replace(/[^a-z0-9]/g, "").length <= 3) {
    const re = new RegExp(`(^|[^a-z0-9])${k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^a-z0-9]|$)`, "i")
    return (t) => re.test(t)
  }
  return (t) => t.toLowerCase().includes(k)
}

/** Positive: ANY keyword must match (comma-separated). Exclude: NO keyword may match. */
export function titleFilter(query: string | undefined, exclude: string | undefined): (title: string) => boolean {
  const pos = (query ?? "").split(",").map((s) => s.trim()).filter(Boolean).map(keywordMatcher)
  const neg = (exclude ?? "").split(",").map((s) => s.trim()).filter(Boolean).map(keywordMatcher)
  return (t) => (pos.length === 0 || pos.some((m) => m(t))) && !neg.some((m) => m(t))
}

/** Slug candidates for discovery: "Glean Work" -> ["gleanwork", "glean-work", "glean"] */
export function slugCandidates(name: string): string[] {
  const words = name.toLowerCase().replace(/&/g, "and").replace(/[^a-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean)
  const cands = [words.join(""), words.join("-"), words[0]]
  return [...new Set(cands.filter((s) => s && s.length >= 2))]
}

/** Parse an ATS job URL back to {ats, slug, jobId}. */
export function parseJobUrl(input: string): { ats: Ats; slug: string; jobId: string } | null {
  const t = input.trim()
  const id = t.match(/^(greenhouse|lever|ashby|smartrecruiters):([^:]+):(.+)$/)
  if (id) return { ats: id[1] as Ats, slug: id[2], jobId: id[3] }
  let m = t.match(/greenhouse\.io\/([^/?#]+)\/jobs\/(\d+)/)
  if (m) return { ats: "greenhouse", slug: m[1], jobId: m[2] }
  m = t.match(/jobs\.(?:eu\.)?lever\.co\/([^/?#]+)\/([0-9a-f-]{36})/)
  if (m) return { ats: "lever", slug: m[1], jobId: m[2] }
  m = t.match(/jobs\.ashbyhq\.com\/([^/?#]+)\/([0-9a-f-]{36})/)
  if (m) return { ats: "ashby", slug: m[1], jobId: m[2] }
  m = t.match(/(?:jobs|careers)\.smartrecruiters\.com\/([^/?#]+)\/(\d+)/)
  if (m) return { ats: "smartrecruiters", slug: m[1], jobId: m[2] }
  const ic = t.match(/^icims:([^:]+):(\d+)$/)
  if (ic) return { ats: "icims", slug: ic[1], jobId: ic[2] }
  const icu = parseIcimsUrl(t)
  if (icu && icu.jobId) return { ats: "icims", slug: icu.slug, jobId: icu.jobId }
  const wid = t.match(/^workday:([\w-]+)\.(wd[\w-]*)\/([^/]+)(\/job\/.+)$/)
  if (wid) return { ats: "workday", slug: wid[1], jobId: `${wid[2]}|${wid[3]}|${wid[4]}` }
  const w = parseWorkdayUrl(t)
  if (w && w.path) return { ats: "workday", slug: w.tenant, jobId: `${w.instance}|${w.site}|${w.path}` }
  return null
}
