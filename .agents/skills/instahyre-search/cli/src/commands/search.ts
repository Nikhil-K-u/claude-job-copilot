import { SEARCH_URL, PAGE_SIZE, jsonFetch, parseSearch, matchesLocation, writeError, type JobCard } from "../helpers.js"

export interface SearchOpts {
  query?: string
  location?: string
  years?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

export function buildUrl(opts: SearchOpts): string {
  const params = new URLSearchParams()
  if (opts.query) params.set("skills", opts.query)
  if (opts.years !== undefined) params.set("years", String(opts.years))
  params.set("offset", String((opts.page - 1) * PAGE_SIZE))
  return `${SEARCH_URL}?${params.toString()}`
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const header = "ID".padEnd(8) + " " + "TITLE".padEnd(42) + " " + "COMPANY".padEnd(28) + " LOCATION"
  const rows = cards.map(
    (c) =>
      `${c.id.padEnd(8)} ${c.title.slice(0, 42).padEnd(42)} ${(c.company || "—").slice(0, 28).padEnd(28)} ${c.location || "—"}`,
  )
  return [header, "-".repeat(header.length + 10), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const body = await jsonFetch(buildUrl(opts))
    let { cards, total } = parseSearch(body)
    if (opts.location) cards = cards.filter((c) => matchesLocation(c, opts.location as string))
    if (opts.limit !== undefined) cards = cards.slice(0, opts.limit)

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards
          .map((c) => `${c.title}\n  ${c.company || "—"} · ${c.location || "—"}\n  skills: ${c.keywords.join(", ") || "—"}\n  id: ${c.id}\n  ${c.url}`)
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify({ meta: { count: cards.length, page: opts.page, total }, results: cards }, null, 2) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
