// Data source: Instahyre's public JSON job-search API (the endpoint that backs
// instahyre.com's own search page). No authentication required. robots.txt
// (User-agent: *) disallows nothing. Search results carry title, company,
// locations and keyword tags - but NO posting date and NO description; the
// public job pages that hold the full description sit behind a Cloudflare
// challenge, so `detail` returns the structured API record instead.

export const BASE_URL = "https://www.instahyre.com"
export const SEARCH_URL = `${BASE_URL}/api/v1/job_search`
/** The API's fixed page size - its `limit` parameter is not honored. */
export const PAGE_SIZE = 35

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; instahyre-cli/1.0)"

/** Fetch JSON with exponential backoff + jitter on 429/5xx. Returns null on 404. */
export async function jsonFetch(url: string): Promise<unknown | null> {
  const maxRetries = 6
  let delay = 1000
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, Accept: "application/json" },
      redirect: "follow",
      signal: AbortSignal.timeout(20000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 1000)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 16000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.json()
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
  keywords: string[]
}

export interface JobDetail extends JobCard {
  description: string | null
  companyTagline: string | null
  companySize: number | null
  companyFounded: number | null
  acceptsOutstation: boolean | null
}

type Raw = Record<string, unknown>

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() !== "" ? v.trim() : null
}

function jobUrl(o: Raw, id: string): string {
  return str(o.public_url) ?? `${BASE_URL}/job-${id}/`
}

/** Normalise one API object into a JobCard. Returns null if it lacks an id or title. */
export function toCard(o: Raw): JobCard | null {
  const id = o.id !== undefined && o.id !== null ? String(o.id) : null
  const title = str(o.title) ?? str(o.candidate_title)
  if (!id || !title) return null
  const employer = (o.employer ?? {}) as Raw
  const loc = str(o.locations)
  return {
    id,
    title,
    company: str(employer.company_name),
    location: loc ? loc.split(",").map((s) => s.trim()).filter(Boolean).join(", ") : null,
    date: null, // the API exposes no posting date
    url: jobUrl(o, id),
    keywords: Array.isArray(o.keywords) ? (o.keywords as unknown[]).filter((k): k is string => typeof k === "string") : [],
  }
}

/** Parse a search response. Each object is normalised independently so one malformed record cannot break the rest. */
export function parseSearch(body: unknown): { cards: JobCard[]; total: number | null } {
  const b = (body ?? {}) as Raw
  const objects = Array.isArray(b.objects) ? (b.objects as Raw[]) : []
  const cards: JobCard[] = []
  for (const o of objects) {
    try {
      const c = toCard(o)
      if (c) cards.push(c)
    } catch {
      // skip a malformed record
    }
  }
  const meta = (b.meta ?? {}) as Raw
  return { cards, total: typeof meta.total_count === "number" ? meta.total_count : null }
}

export function toDetail(o: Raw): JobDetail | null {
  const card = toCard(o)
  if (!card) return null
  const employer = (o.employer ?? {}) as Raw
  const note = str(employer.instahyre_note)
  const parts: string[] = []
  if (card.keywords.length) parts.push(`Skills: ${card.keywords.join(", ")}`)
  if (note) parts.push(`About the company: ${note}`)
  return {
    ...card,
    description: parts.length ? parts.join("\n\n") : null,
    companyTagline: str(employer.company_tagline),
    companySize: typeof employer.employee_count === "number" ? employer.employee_count : null,
    companyFounded: typeof employer.company_founded === "number" ? employer.company_founded : null,
    acceptsOutstation: typeof o.accept_outstation === "boolean" ? o.accept_outstation : null,
  }
}

/** Client-side location filter (the API ignores every location parameter). "remote" also matches "Work From Home". */
export function matchesLocation(card: JobCard, location: string): boolean {
  const want = location.toLowerCase().trim()
  const have = (card.location ?? "").toLowerCase()
  if (!want) return true
  if (have.includes(want)) return true
  if ((want === "remote" || want === "wfh") && have.includes("work from home")) return true
  // Common alternate city names used on Instahyre.
  const aliases: Record<string, string[]> = {
    bengaluru: ["bangalore"],
    bangalore: ["bengaluru"],
    gurugram: ["gurgaon"],
    gurgaon: ["gurugram"],
    mumbai: ["bombay", "navi mumbai"],
  }
  return (aliases[want] ?? []).some((a) => have.includes(a))
}

/** Parse the numeric job id out of an id or an Instahyre URL. */
export function idFromInput(input: string): string | null {
  const t = input.trim()
  if (/^\d+$/.test(t)) return t
  const m = t.match(/job-(\d+)/) || t.match(/job_search\/(\d+)/)
  return m ? m[1] : null
}
