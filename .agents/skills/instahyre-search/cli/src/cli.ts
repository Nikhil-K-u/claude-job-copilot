#!/usr/bin/env bun
// Self-contained CLI for searching tech jobs in India on Instahyre's public
// job-search JSON API. No external CLI framework, so it runs anywhere `bun` is
// available with zero install beyond the repo clone.
//
// Personal use only. Keep volume low: the API rate-limits quickly (HTTP 429).

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit" }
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

const HELP = `instahyre-cli — search tech jobs in India on Instahyre

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords / skills (e.g. "security engineer", "langchain"). Recommended.
  --location, -l <text>   City filter, applied client-side to each page (e.g. "Hyderabad",
                          "Bangalore", "Remote"). Bengaluru/Bangalore and Gurugram/Gurgaon both match.
  --years <n>             Candidate's years of experience - returns roles open to that level.
  --page <n>              1-indexed page (35 results/page, fixed by the API). Default 1.
  --limit, -n <n>         Cap results emitted (client-side).
  --format <fmt>          json (default) | table | plain.

  No --jobage: the API returns no posting dates (every result has date: null).

EXAMPLES
  bun run src/cli.ts search -q "security engineer" --years 1 --format table
  bun run src/cli.ts search -q "langchain" -l "Hyderabad" --format table
  bun run src/cli.ts detail 433344 --format plain

Personal use only — keep volume low (the API rate-limits with HTTP 429).
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "years", "page", "limit", "format", "help", "h"]),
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
      const hint = key === "jobage" ? " (Instahyre exposes no posting dates, so --jobage is unsupported)" : ""
      return err(
        `unknown flag --${key} for '${cmd}'${hint} - flags are never silently ignored, because a discarded filter changes what the search returns; see --help`,
        "UNKNOWN_FLAG",
      )
    }
  }

  if (cmd === "search") {
    const parseIntFlag = (name: string, raw: string | boolean | string[], min: number): number | null => {
      const val = typeof raw === "string" ? Number(raw.trim()) : NaN
      if (!Number.isInteger(val) || val < min) {
        err(`--${name} must be a whole number of at least ${min}, got "${raw}"`, "BAD_ARG")
        return null
      }
      return val
    }
    let years: number | undefined
    let page = 1
    let limit: number | undefined
    if (flags.years !== undefined) {
      const v = parseIntFlag("years", flags.years, 0)
      if (v === null) return 1
      years = v
    }
    if (flags.page !== undefined) {
      const v = parseIntFlag("page", flags.page, 1)
      if (v === null) return 1
      page = v
    }
    if (flags.limit !== undefined) {
      const v = parseIntFlag("limit", flags.limit, 1)
      if (v === null) return 1
      limit = v
    }
    const fmt = (flags.format as string) || "json"
    const opts: SearchOpts = {
      query: typeof flags.query === "string" ? flags.query : undefined,
      location: typeof flags.location === "string" ? flags.location : undefined,
      years,
      page,
      limit,
      format: (["json", "table", "plain"].includes(fmt) ? fmt : "json") as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return err("detail requires an <id|url>", "NO_ID")
    const fmt = (flags.format as string) || "json"
    const opts: DetailOpts = { id, format: (fmt === "plain" ? "plain" : "json") as DetailOpts["format"] }
    return runDetail(opts)
  }

  return err(`Unknown command "${cmd}"`, "BAD_CMD")
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n",
    )
    process.exit(1)
  })
