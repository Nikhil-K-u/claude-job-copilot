import { ATS_LIST, fetchBoard, loadCompanies, saveCompanies, slugCandidates, matchesLocation, parseWorkdayUrl, parseIcimsUrl, writeError, type Ats, type Company } from "../helpers.js"

export interface DiscoverOpts {
  names: string[]
  slug?: string
  /** Workday careers URL hint - Workday boards cannot be derived from a name. */
  workday?: string
  /** iCIMS careers URL hint (https://<slug>.icims.com/...) */
  icims?: string
  vendors: Ats[]
  write: boolean
  format: "json" | "table"
}

interface Found { name: string; ats: Ats; slug: string; instance?: string; site?: string; jobCount: number; indiaCount: number }

/**
 * Resolve company names to live ATS boards by probing the public APIs (career-ops
 * discover-ats). A company resolves when a board exists AND lists >= 1 job. The
 * first vendor+slug that resolves wins. Preview by default; --write appends.
 */
export async function runDiscover(opts: DiscoverOpts): Promise<number> {
  try {
    const existing = loadCompanies()
    const resolved: Found[] = []
    const unresolved: { name: string; tried: string[]; emptyBoards: string[] }[] = []
    const duplicates: string[] = []

    for (const name of opts.names) {
      if (existing.some((c) => c.name.toLowerCase() === name.toLowerCase())) {
        duplicates.push(name)
        continue
      }
      if (opts.icims) {
        const ic = parseIcimsUrl(opts.icims)
        if (!ic) { unresolved.push({ name, tried: [opts.icims], emptyBoards: [] }); continue }
        try {
          const all = await fetchBoard({ name, ats: "icims", slug: ic.slug })
          if (all && all.length) resolved.push({ name, ats: "icims", slug: ic.slug, jobCount: all.length, indiaCount: 0 })
          else unresolved.push({ name, tried: [`icims:${ic.slug}`], emptyBoards: all ? [`icims:${ic.slug}`] : [] })
        } catch {
          unresolved.push({ name, tried: [`icims:${ic.slug}`], emptyBoards: [] })
        }
        continue
      }
      if (opts.workday) {
        const w = parseWorkdayUrl(opts.workday)
        if (!w) {
          unresolved.push({ name, tried: [opts.workday], emptyBoards: [] })
          continue
        }
        const c: Company = { name, ats: "workday", slug: w.tenant, instance: w.instance, site: w.site }
        try {
          // Probe cheaply: one page of the full board for "exists", one server-side "India" search for the count.
          const all = await fetchBoard(c, { maxPages: 1 })
          const india = all && all.length ? await fetchBoard(c, { searchText: "India", locationHint: "India", maxPages: 25 }) : null
          if (all && all.length) resolved.push({ name, ats: "workday", slug: w.tenant, instance: w.instance, site: w.site, jobCount: all.length, indiaCount: india?.length ?? 0 })
          else unresolved.push({ name, tried: [`workday:${w.tenant}.${w.instance}/${w.site}`], emptyBoards: all ? [`workday:${w.tenant}`] : [] })
        } catch {
          unresolved.push({ name, tried: [`workday:${w.tenant}.${w.instance}/${w.site}`], emptyBoards: [] })
        }
        continue
      }
      const slugs = opts.slug ? [opts.slug] : slugCandidates(name)
      const tried: string[] = []
      const empty: string[] = []
      let hit: Found | null = null
      outer: for (const ats of opts.vendors) {
        for (const slug of slugs) {
          tried.push(`${ats}:${slug}`)
          try {
            const board = await fetchBoard({ name, ats, slug })
            if (board === null) continue
            if (board.length === 0) { empty.push(`${ats}:${slug}`); continue }
            hit = { name, ats, slug, jobCount: board.length, indiaCount: board.filter((j) => matchesLocation(j.location, "india")).length }
            break outer
          } catch {
            // network error on one probe - keep trying the rest
          }
        }
      }
      if (hit) resolved.push(hit)
      else unresolved.push({ name, tried, emptyBoards: empty })
    }

    if (opts.write && resolved.length) {
      const today = new Date().toISOString().slice(0, 10)
      const next: Company[] = [...existing, ...resolved.map((r) => ({
        name: r.name, ats: r.ats, slug: r.slug,
        ...(r.ats === "workday" ? { instance: r.instance, site: r.site } : {}),
        enabled: true,
        notes: r.ats === "workday" ? `discovered ${today}: live board, ${r.indiaCount} postings matching "India"` : r.ats === "icims" ? `discovered ${today}: ${r.jobCount} live postings in sitemap (locations resolved per posting at search time)` : `discovered ${today}: ${r.jobCount} jobs, ${r.indiaCount} in India`,
      }))]
      saveCompanies(next)
    }

    if (opts.format === "table") {
      for (const r of resolved) process.stdout.write(`OK   ${r.name.padEnd(24)} ${r.ats.padEnd(16)} ${(r.site ? `${r.slug}.${r.instance}/${r.site}` : r.slug).padEnd(22)} ${r.ats === "workday" ? "live" : `jobs=${r.jobCount}`} india=${r.indiaCount}\n`)
      for (const u of unresolved) process.stdout.write(`--   ${u.name.padEnd(24)} not found (tried ${u.tried.length} boards${u.emptyBoards.length ? `; empty: ${u.emptyBoards.join(", ")}` : ""})\n`)
      for (const d of duplicates) process.stdout.write(`dup  ${d} (already tracked)\n`)
      process.stdout.write(opts.write ? `\nwritten: ${resolved.length}\n` : `\npreview only - re-run with --write to add ${resolved.length} companies\n`)
    } else {
      process.stdout.write(JSON.stringify({ meta: { resolved: resolved.length, unresolved: unresolved.length, duplicates: duplicates.length, written: opts.write && resolved.length > 0 }, resolved, unresolved, duplicates }, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DISCOVER_FAILED")
    return 1
  }
}

export { ATS_LIST }
