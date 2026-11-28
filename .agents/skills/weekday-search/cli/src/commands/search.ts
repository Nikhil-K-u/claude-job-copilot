import {
  DEFAULT_CATEGORIES, PAGE_DELAY_MS, loadEntries, matchesQuery, matchesLocation, slugParts, idFromUrl,
  textFetch, parseJobPage, sleep, writeError, type JobCard,
} from "../helpers.js"

/** Candidates per page. Each costs one job-page fetch when enrichment is on. */
export const PAGE_SIZE = 20

export interface SearchOpts {
  query?: string
  location?: string
  jobage?: number
  categories: string[] | "all"
  page: number
  limit?: number
  enrich: boolean
  format: "json" | "table" | "plain"
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const header = "TITLE".padEnd(40) + " " + "COMPANY".padEnd(24) + " " + "LOCATION".padEnd(28) + " DATE"
  const rows = cards.map(
    (c) =>
      `${c.title.slice(0, 40).padEnd(40)} ${(c.company || "—").slice(0, 24).padEnd(24)} ${(c.location || "—").slice(0, 28).padEnd(28)} ${c.date || "—"}`,
  )
  return [header, "-".repeat(header.length + 4), ...rows.flatMap((r, i) => [r, `  ${cards[i].id}`])].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    let entries = await loadEntries(opts.categories)
    const cutoff = opts.jobage !== undefined ? Date.now() - opts.jobage * 86400000 : null
    entries = entries.filter((e) => {
      if (opts.query && !slugParts(e.slug).title) return false // bare "wkdy<id>" slugs carry no keywords
      if (!matchesQuery(e.slug, opts.query)) return false
      if (cutoff !== null && (!e.lastmod || Date.parse(e.lastmod) < cutoff)) return false
      return true
    })
    const seen = new Set<string>()
    entries = entries.filter((e) => (seen.has(e.url) ? false : (seen.add(e.url), true)))
    entries.sort((a, b) => (b.lastmod ?? "").localeCompare(a.lastmod ?? ""))
    const total = entries.length
    const pageEntries = entries.slice((opts.page - 1) * PAGE_SIZE, opts.page * PAGE_SIZE)

    let cards: JobCard[] = []
    for (const e of pageEntries) {
      if (opts.limit !== undefined && cards.length >= opts.limit) break
      if (!opts.enrich) {
        const p = slugParts(e.slug)
        cards.push({ id: idFromUrl(e.url), title: p.title ?? e.slug, company: p.company, location: null, date: e.lastmod?.slice(0, 10) ?? null, url: e.url, active: null })
        continue
      }
      if (cards.length || e !== pageEntries[0]) await sleep(PAGE_DELAY_MS)
      const job = parseJobPage(await textFetch(e.url), e.url)
      if (!job || job.active === false) continue // gone or expired
      if (opts.location && !matchesLocation(job.location, opts.location)) continue
      const { description, employmentType, minExperience, salary, deadline, applyUrl, mustHaveSkills, ...card } = job
      cards.push(card)
    }
    if (opts.location && !opts.enrich) cards = [] // unreachable: cli.ts rejects --location with --no-enrich

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards.map((c) => `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}\n  id: ${c.id}\n  ${c.url}`).join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(JSON.stringify({ meta: { count: cards.length, page: opts.page, total }, results: cards }, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}

export { DEFAULT_CATEGORIES }
