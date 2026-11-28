#!/usr/bin/env bun
// Self-contained CLI for searching jobs on Weekday (jobs.weekday.works) through
// its public sitemaps and server-rendered job pages. No external CLI framework,
// so it runs anywhere `bun` is available with zero install beyond the repo clone.
//
// Personal use only. Keep volume low; job pages are fetched 1s apart.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { DEFAULT_CATEGORIES } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit", c: "category" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("--") || a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) {
        flags[key] = true
      } else {
        flags[key] = next
        i++
      }
    } else {
      ;(flags._ as string[]).push(a)
    }
  }
  return flags
}

const HELP = `weekday-cli — search startup & tech jobs (mostly India) on Weekday

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|slug|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords matched against the job URL (title + company words;
                          every word must match, prefix match). e.g. "security engineer".
  --location, -l <text>   City filter from each job page (e.g. "Hyderabad", "Bangalore", "Remote").
  --jobage <days>         Only jobs whose sitemap lastmod is within N days.
  --category, -c <list>   Sitemap categories, comma-separated, or "all".
                          Default: ${DEFAULT_CATEGORIES.join(",")}
  --page <n>              1-indexed page of 20 candidates (newest first). Default 1.
  --limit, -n <n>         Cap results emitted.
  --no-enrich             Skip job-page fetches: title/company guessed from the URL, no location.
                          Fast discovery pass; cannot be combined with --location.
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "security engineer" --jobage 14 --format table
  bun run src/cli.ts search -q "genai" -l "Hyderabad" --format table
  bun run src/cli.ts detail associate-software-engineer-at-boeing-wkdyci5vvv --format plain

Personal use only — keep volume low.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "jobage", "category", "page", "limit", "no-enrich", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

function err(error: string, code: string): number {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
  return 1
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  const knownFlags = KNOWN_FLAGS[cmd]
  if (knownFlags) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || knownFlags.has(key)) continue
      return err(
        `unknown flag --${key} for '${cmd}' - flags are never silently ignored, because a discarded filter changes what the search returns; see --help`,
        "UNKNOWN_FLAG",
      )
    }
  }

  if (cmd === "search") {
    const intFlag = (name: string, raw: string | boolean | string[]): number | null => {
      const val = typeof raw === "string" ? Number(raw.trim()) : NaN
      if (!Number.isInteger(val) || val < 1) {
        err(`--${name} must be a whole number of at least 1, got "${raw}"`, "BAD_ARG")
        return null
      }
      return val
    }
    const nums: Record<string, number | undefined> = {}
    for (const name of ["jobage", "page", "limit"]) {
      if (flags[name] === undefined) continue
      const v = intFlag(name, flags[name])
      if (v === null) return 1
      nums[name] = v
    }
    const enrich = !flags["no-enrich"]
    const location = typeof flags.location === "string" ? flags.location : undefined
    if (location && !enrich) return err("--location needs the job pages, so it cannot be combined with --no-enrich", "BAD_ARG")
    let categories: string[] | "all" = DEFAULT_CATEGORIES
    if (typeof flags.category === "string") {
      categories = flags.category === "all" ? "all" : flags.category.split(",").map((c) => c.trim()).filter(Boolean)
    }
    const fmt = (flags.format as string) || "json"
    const opts: SearchOpts = {
      query: typeof flags.query === "string" ? flags.query : undefined,
      location,
      jobage: nums.jobage,
      categories,
      page: nums.page ?? 1,
      limit: nums.limit,
      enrich,
      format: (["json", "table", "plain"].includes(fmt) ? fmt : "json") as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return err("detail requires an <id|slug|url>", "NO_ID")
    const fmt = (flags.format as string) || "json"
    const opts: DetailOpts = { id, format: (fmt === "plain" ? "plain" : "json") as DetailOpts["format"] }
    return runDetail(opts)
  }

  return err(`Unknown command "${cmd}"`, "BAD_CMD")
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n")
    process.exit(1)
  })
