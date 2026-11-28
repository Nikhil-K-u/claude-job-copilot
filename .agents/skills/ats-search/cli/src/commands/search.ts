import { loadCompanies, fetchBoard, matchesLocation, titleFilter, workdayAgeDays, isMultiLocationLabel, resolveWorkdayLocations, resolveIcimsDetails, writeError, type JobCard, type Company } from "../helpers.js"

export interface SearchOpts {
  query?: string
  exclude?: string
  location?: string
  jobage?: number
  company?: string
  page: number
  limit?: number
  concurrency: number
  withDescription: boolean
  /** Return every match in one response (no PAGE_SIZE paging). */
  all?: boolean
  format: "json" | "table" | "plain"
}

export const PAGE_SIZE = 50

async function pool<T, R>(items: T[], n: number, fn: (t: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(items.length)
  let i = 0
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => {
    while (i < items.length) {
      const k = i++
      out[k] = await fn(items[k])
    }
  }))
  return out
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const header = "TITLE".padEnd(46) + " " + "COMPANY".padEnd(18) + " " + "LOCATION".padEnd(30) + " DATE"
  const rows = cards.map((c) => `${c.title.slice(0, 46).padEnd(46)} ${(c.company || "—").slice(0, 18).padEnd(18)} ${(c.location || "—").slice(0, 30).padEnd(30)} ${c.date || "—"}\n  ${c.url}`)
  return [header, "-".repeat(header.length + 6), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    let companies: Company[] = loadCompanies().filter((c) => c.enabled !== false)
    if (opts.company) {
      const want = opts.company.toLowerCase()
      companies = companies.filter((c) => c.name.toLowerCase().includes(want) || c.slug.toLowerCase() === want)
      if (companies.length === 0) {
        writeError(`no tracked company matches "${opts.company}" - add it with: discover "${opts.company}" --write`, "UNKNOWN_COMPANY")
        return 1
      }
    }
    const keep = titleFilter(opts.query, opts.exclude)
    const cutoff = opts.jobage !== undefined ? Date.now() - opts.jobage * 86400000 : null
    const errors: { company: string; error: string }[] = []
    const missing: string[] = []

    const boards = await pool(companies, opts.concurrency, async (c) => {
      try {
        // Workday, Oracle, Eightfold and Amazon boards run to thousands of postings: narrow server-side by location.
        const board = await fetchBoard(c, ["workday", "oracle", "eightfold", "amazon"].includes(c.ats) && opts.location ? { searchText: opts.location, locationHint: opts.location } : {})
        if (board === null) missing.push(`${c.name} (${c.ats}:${c.slug})`)
        return board ?? []
      } catch (e) {
        errors.push({ company: c.name, error: e instanceof Error ? e.message : String(e) })
        return []
      }
    })

    // Title filter first (cheap), then resolve hidden multi-city Workday locations for the
    // survivors only - one detail GET each - before the location filter runs.
    let titled = boards.flat().filter((j) => keep(j.title))
    if (opts.location) {
      const hidden = titled.filter((j) => j.ats === "workday" && isMultiLocationLabel(j.location))
      await pool(hidden, opts.concurrency, async (j) => { j.location = await resolveWorkdayLocations(j) })
    }
    // iCIMS sitemap cards carry a slug title and lastmod but no location. lastmod is never
    // earlier than datePosted, so dropping stale lastmods first is safe; then one page GET
    // per survivor fills the real title, locations and datePosted. Re-check the title after.
    const icims = titled.filter((j) => j.ats === "icims" && (cutoff === null || !j.date || Date.parse(j.date) >= cutoff))
    const gone = new Set<string>()
    await pool(icims, opts.concurrency, async (j) => { if (!(await resolveIcimsDetails(j))) gone.add(j.id) })
    titled = titled.filter((j) => j.ats !== "icims" || (icims.includes(j) && !gone.has(j.id) && keep(j.title)))
    let cards = titled.filter((j) => {
      if (opts.location && !matchesLocation(j.location, opts.location)) return false
      // Undated postings pass the age filter - don't penalise missing data (career-ops rule) -
      // except Workday's "Posted 30+ Days Ago", which is unambiguously at least 30 days old.
      if (cutoff !== null && j.date && Date.parse(j.date) < cutoff) return false
      if (opts.jobage !== undefined && opts.jobage <= 30 && j.postedLabel && workdayAgeDays(j.postedLabel) === null && /30\+/.test(j.postedLabel)) return false
      return true
    })
    cards.sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""))
    const total = cards.length
    if (!opts.all) cards = cards.slice((opts.page - 1) * PAGE_SIZE, opts.page * PAGE_SIZE)
    if (opts.limit !== undefined) cards = cards.slice(0, opts.limit)
    if (!opts.withDescription) cards = cards.map(({ description, ...c }) => c)

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(cards.map((c) => `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}\n  id: ${c.id}\n  ${c.url}`).join("\n\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify({ meta: { count: cards.length, page: opts.page, total, companies: companies.length, missingBoards: missing, errors }, results: cards }, null, 2) + "\n")
    }
    if (opts.format !== "json" && (errors.length || missing.length)) {
      process.stderr.write(JSON.stringify({ warning: "some boards failed or no longer exist", missingBoards: missing, errors }) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
