// Data source: Weekday (jobs.weekday.works). The job-list API
// (prod4.weekday.technology/jds/fetchJds) returns 401 without a candidate
// session, so this CLI searches the PUBLIC SITEMAPS instead: the sitemap index
// lists per-category sitemaps of every live job URL with a <lastmod>. Job URLs
// are "<title-slug>-at-<company-slug>-wkdy<id>", so keywords are matched against
// the slug, then each hit's server-rendered job page is fetched for exact
// title/company/location/date. robots.txt allows both the sitemaps and job pages.

import { tmpdir } from "os"
import { join } from "path"
import { mkdirSync, readFileSync, writeFileSync, statSync } from "fs"

export const BASE_URL = "https://jobs.weekday.works"
export const SITEMAP_INDEX = `${BASE_URL}/sitemap.xml`
export const DEFAULT_CATEGORIES = ["software_engineering", "data_ml_ai"]
const CACHE_DIR = join(tmpdir(), "weekday-cli-cache")
const CACHE_TTL_MS = 6 * 60 * 60 * 1000
/** Politeness delay between job-page fetches (www robots.txt sets Crawl-delay: 1). */
export const PAGE_DELAY_MS = 1000

const UA = "Mozilla/5.0 (compatible; weekday-cli/1.0)"

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Fetch text with exponential backoff + jitter on 429/5xx. Returns "" on 404. */
export async function textFetch(url: string): Promise<string> {
  const maxRetries = 6
  let delay = 1000
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, Accept: "text/html,application/xml;q=0.9,*/*;q=0.8" },
      redirect: "follow",
      signal: AbortSignal.timeout(30000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      await sleep(delay + Math.floor(Math.random() * 1000))
      delay = Math.min(delay * 2, 16000)
      continue
    }
    if (response.status === 404) return ""
    if (!response.ok) throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    return response.text()
  }
  throw new Error("Request failed after max retries")
}

/** Fetch a sitemap through a small on-disk cache (6h TTL) - each file is ~1.5 MB. */
async function cachedFetch(url: string): Promise<string> {
  const file = join(CACHE_DIR, url.replace(/[^a-zA-Z0-9.-]/g, "_"))
  try {
    if (Date.now() - statSync(file).mtimeMs < CACHE_TTL_MS) return readFileSync(file, "utf8")
  } catch {
    // cache miss
  }
  const body = await textFetch(url)
  try {
    mkdirSync(CACHE_DIR, { recursive: true })
    writeFileSync(file, body)
  } catch {
    // cache is best-effort
  }
  return body
}

export interface SitemapEntry {
  url: string
  slug: string
  lastmod: string | null
  category: string
}

export function parseSitemapIndex(xml: string): string[] {
  return [...xml.matchAll(/<loc>\s*([^<\s]+)\s*<\/loc>/g)].map((m) => m[1])
}

/** Weekday's sitemap double-encodes (`%2523` = "#", `%25E2%2580%2593` = "–"): decode until stable. */
export function fullyDecode(s: string): string {
  let cur = s
  for (let i = 0; i < 3; i++) {
    let next: string
    try {
      next = decodeURIComponent(cur)
    } catch {
      return cur // malformed escape - keep the last good form
    }
    if (next === cur) return cur
    cur = next
  }
  return cur
}

export function parseSitemap(xml: string, category: string): SitemapEntry[] {
  const out: SitemapEntry[] = []
  for (const chunk of xml.split("<url>").slice(1)) {
    const loc = chunk.match(/<loc>\s*([^<\s]+)\s*<\/loc>/)
    if (!loc) continue
    const lm = chunk.match(/<lastmod>\s*([^<\s]+)\s*<\/lastmod>/)
    const url = loc[1]
    const slug = fullyDecode(url.replace(/^https?:\/\/[^/]+\//, "")).toLowerCase()
    out.push({ url, slug, lastmod: lm ? lm[1] : null, category })
  }
  return out
}

/** Category name from a sitemap URL, e.g. ".../software_engineering-1.xml" -> "software_engineering". */
export function categoryOf(sitemapUrl: string): string {
  const m = sitemapUrl.match(/\/([a-z_]+)-\d+\.xml$/)
  return m ? m[1] : "unknown"
}

export async function loadEntries(categories: string[] | "all"): Promise<SitemapEntry[]> {
  const index = parseSitemapIndex(await cachedFetch(SITEMAP_INDEX))
  const maps = index.filter((u) => categories === "all" || categories.includes(categoryOf(u)))
  const entries: SitemapEntry[] = []
  for (const m of maps) entries.push(...parseSitemap(await cachedFetch(m), categoryOf(m)))
  return entries
}

/** Title and company guessed from the slug ("<title>-at-<company>-wkdy<id>"); null for bare "wkdy<id>" slugs. */
export function slugParts(slug: string): { title: string | null; company: string | null } {
  const base = slug.replace(/-?wkdy[a-z0-9]+$/, "")
  if (!base) return { title: null, company: null }
  const i = base.lastIndexOf("-at-")
  const words = (s: string) => s.split("-").filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join(" ").replace(/\s*–\s*/g, " – ")
  return i === -1 ? { title: words(base), company: null } : { title: words(base.slice(0, i)), company: words(base.slice(i + 4)) }
}

/** Every query word must appear as a slug token (prefix match, so "secur" also works). */
export function matchesQuery(slug: string, query: string | undefined): boolean {
  if (!query) return true
  const tokens = slug.replace(/-?wkdy[a-z0-9]+$/, "").split("-")
  const words = query.toLowerCase().split(/[^a-z0-9+#]+/).filter(Boolean)
  return words.every((w) => tokens.some((t) => t.startsWith(w)))
}

export interface JobCard {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  active: boolean | null
}

export interface JobDetail extends JobCard {
  description: string | null
  employmentType: string | null
  minExperience: number | null
  salary: string | null
  deadline: string | null
  applyUrl: string | null
  mustHaveSkills: string[]
}

/** The job's canonical slug (the URL path) - what `detail` accepts. A bare "wkdy<id>" only resolves for slug-less jobs. */
export function idFromUrl(url: string): string {
  return url.replace(/^https?:\/\/[^/]+\//, "").replace(/\/$/, "")
}

function numericEntity(cp: number): string {
  return cp >= 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : ""
}

export function htmlToText(html: string): string {
  return html
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|h[1-6]|li|ul|ol|tr)>/gi, "\n")
    .replace(/<li[^>]*>/gi, "- ")
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&nbsp;/g, " ")
    .replace(/&#(\d+);/g, (_, d) => numericEntity(parseInt(d, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, h) => numericEntity(parseInt(h, 16)))
    .replace(/[ \t]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

type Raw = Record<string, unknown>
const s = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null)

/** Parse a server-rendered job page (Next.js __NEXT_DATA__ plus schema.org JobPosting). Null if not a job page. */
export function parseJobPage(html: string, url: string): JobDetail | null {
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/)
  if (!m) return null
  let pp: Raw
  try {
    pp = ((JSON.parse(m[1]) as Raw).props as Raw)?.pageProps as Raw
  } catch {
    return null
  }
  const jd = (pp?.jobDetails ?? null) as Raw | null
  if (!jd || !s(jd.jobTitle)) return null

  let posting: Raw = {}
  for (const ld of html.matchAll(/<script type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)) {
    try {
      const o = JSON.parse(ld[1]) as Raw
      if (o["@type"] === "JobPosting") posting = o
    } catch {
      // ignore a malformed block
    }
  }

  const locs = Array.isArray(jd.locationList) ? (jd.locationList as unknown[]).filter((x): x is string => typeof x === "string") : []
  const min = typeof jd.minimumSalary === "number" ? jd.minimumSalary : null
  const max = typeof jd.maximumSalary === "number" ? jd.maximumSalary : null
  const cur = s(jd.salaryCurrencyCode) ?? ""
  const salary = min || max ? `${cur} ${min ?? "?"}-${max ?? "?"}`.trim() : null
  const about = s(jd.aboutRole) ?? s(posting.description)
  const active = typeof pp.expired === "boolean" ? !pp.expired : null

  return {
    id: idFromUrl(url),
    title: s(jd.jobTitle) as string,
    company: s(jd.companyName),
    location: locs.length ? locs.join("; ") : null,
    date: (s(jd.addedOn) ?? s(posting.datePosted))?.slice(0, 10) ?? null,
    url,
    active,
    description: about ? htmlToText(about) : null,
    employmentType: s(jd.employmentType),
    minExperience: typeof jd.minimumExperience === "number" ? jd.minimumExperience : null,
    salary,
    deadline: s(posting.validThrough)?.slice(0, 10) ?? null,
    applyUrl: s(jd.directJobLink) ?? s(jd.careersPageLink),
    mustHaveSkills: Array.isArray(jd.mustHaveSkills) ? (jd.mustHaveSkills as unknown[]).map(String) : [],
  }
}

/** Location match against the page's location list; "remote" matches remote/anywhere. */
export function matchesLocation(location: string | null, want: string): boolean {
  const have = (location ?? "").toLowerCase()
  const w = want.toLowerCase().trim()
  if (have.includes(w)) return true
  const aliases: Record<string, string[]> = {
    bengaluru: ["bangalore"], bangalore: ["bengaluru"], gurugram: ["gurgaon"], gurgaon: ["gurugram"],
    remote: ["remote", "anywhere", "work from home"], india: ["india"],
  }
  return (aliases[w] ?? []).some((a) => have.includes(a))
}
