#!/usr/bin/env bun
// Self-contained CLI that searches tracked companies' own career boards through
// the public Greenhouse / Lever / Ashby / SmartRecruiters job-board APIs.
// Strategy ported from career-ops (modes/scan.md Level 2, discover-ats.mjs).

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { runDiscover, type DiscoverOpts } from "./commands/discover.js"
import { ATS_LIST, loadCompanies, type Ats } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit", x: "exclude", c: "company" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) flags[key] = true
      else { flags[key] = next; i++ }
    } else (flags._ as string[]).push(a)
  }
  return flags
}

const HELP = `ats-cli — search company career boards via public ATS APIs (Greenhouse, Lever, Ashby, SmartRecruiters, Workday)

USAGE
  bun run src/cli.ts search [flags]                 all enabled companies in ../companies.json
  bun run src/cli.ts detail <url|id> [--format json|plain]
  bun run src/cli.ts discover <name>... [--slug s] [--vendors gh,lever,ashby,sr] [--write]
  bun run src/cli.ts discover <name> --workday <careers URL> [--write]   (Workday needs its careers URL)
  bun run src/cli.ts discover <name> --icims <careers URL> [--write]     (iCIMS: https://<slug>.icims.com)
  bun run src/cli.ts companies                       list tracked companies

SEARCH FLAGS
  --query, -q <list>      Title keywords, comma-separated; ANY must match. 2-3 letter
                          keywords ("AI", "SOC", "ML") match whole words only.
  --exclude, -x <list>    Title keywords that reject a posting (e.g. "Senior,Staff,Lead").
  --location, -l <text>   Location filter. "India" matches every major Indian city. On Workday boards it is
                          also sent as the server-side search, which is what keeps 2000-posting boards cheap.
  --jobage <days>         Drop postings dated older than N days (undated postings pass).
  --company, -c <name>    Only this tracked company.
  --page <n>, --limit, -n <n>, --concurrency <n> (default 4), --with-description, --all (every match, no paging)
  --format <fmt>          json (default) | table | plain

EXAMPLES
  bun run src/cli.ts search -q "security,AI,LLM,software engineer" -x "Senior,Staff,Lead,Principal,Manager" -l India --jobage 30 --format table
  bun run src/cli.ts discover "Zscaler" "Rubrik" "Postman"
  bun run src/cli.ts detail https://job-boards.greenhouse.io/gleanwork/jobs/4712438005 --format plain
`

const KNOWN: Record<string, Set<string>> = {
  search: new Set(["query", "exclude", "location", "jobage", "company", "page", "limit", "concurrency", "with-description", "all", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
  discover: new Set(["slug", "workday", "icims", "vendors", "write", "format", "help", "h"]),
  companies: new Set(["format", "help", "h"]),
}

function err(error: string, code: string): number {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
  return 1
}

function intFlag(name: string, raw: string | boolean | string[], min = 1): number | null {
  const v = typeof raw === "string" ? Number(raw.trim()) : NaN
  if (!Number.isInteger(v) || v < min) {
    err(`--${name} must be a whole number of at least ${min}, got "${raw}"`, "BAD_ARG")
    return null
  }
  return v
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]
  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }
  const known = KNOWN[cmd]
  if (!known) return err(`Unknown command "${cmd}"`, "BAD_CMD")
  for (const key of Object.keys(flags)) {
    if (key !== "_" && !known.has(key)) {
      return err(`unknown flag --${key} for '${cmd}' - flags are never silently ignored, because a discarded filter changes what the search returns; see --help`, "UNKNOWN_FLAG")
    }
  }
  const fmt = typeof flags.format === "string" ? flags.format : "json"

  if (cmd === "search") {
    const n: Record<string, number | undefined> = {}
    for (const k of ["jobage", "page", "limit", "concurrency"]) {
      if (flags[k] === undefined) continue
      const v = intFlag(k, flags[k])
      if (v === null) return 1
      n[k] = v
    }
    const s = (k: string) => (typeof flags[k] === "string" ? (flags[k] as string) : undefined)
    const opts: SearchOpts = {
      query: s("query"), exclude: s("exclude"), location: s("location"), company: s("company"),
      jobage: n.jobage, page: n.page ?? 1, limit: n.limit, concurrency: Math.min(n.concurrency ?? 4, 8),
      withDescription: Boolean(flags["with-description"]),
      all: Boolean(flags.all),
      format: (["json", "table", "plain"].includes(fmt) ? fmt : "json") as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return err("detail requires a job <url|id>", "NO_ID")
    const opts: DetailOpts = { id, format: fmt === "plain" ? "plain" : "json" }
    return runDetail(opts)
  }

  if (cmd === "discover") {
    const names = (flags._ as string[]).slice(1)
    if (!names.length) return err("discover requires at least one company name", "NO_NAMES")
    const map: Record<string, Ats> = { gh: "greenhouse", greenhouse: "greenhouse", lever: "lever", ashby: "ashby", sr: "smartrecruiters", smartrecruiters: "smartrecruiters" }
    let vendors: Ats[] = ATS_LIST
    if (typeof flags.vendors === "string") {
      const parts = flags.vendors.split(",").map((v) => v.trim().toLowerCase())
      const bad = parts.filter((p) => !map[p])
      if (bad.length) return err(`unknown vendor(s): ${bad.join(", ")} - use gh, lever, ashby, sr`, "BAD_ARG")
      vendors = [...new Set(parts.map((p) => map[p]))]
    }
    if (typeof flags.slug === "string" && names.length > 1) return err("--slug applies to a single company name", "BAD_ARG")
    if (typeof flags.workday === "string" && names.length > 1) return err("--workday applies to a single company name", "BAD_ARG")
    const opts: DiscoverOpts = { names, slug: typeof flags.slug === "string" ? flags.slug : undefined, workday: typeof flags.workday === "string" ? flags.workday : undefined, icims: typeof flags.icims === "string" ? flags.icims : undefined, vendors, write: Boolean(flags.write), format: fmt === "table" ? "table" : "json" }
    return runDiscover(opts)
  }

  // companies
  const list = loadCompanies()
  if (fmt === "table") {
    for (const c of list) process.stdout.write(`${c.enabled === false ? "off" : "on "}  ${c.name.padEnd(24)} ${c.ats.padEnd(16)} ${(c.site ? `${c.slug}.${c.instance}/${c.site}` : c.slug).padEnd(22)} ${c.notes ?? ""}\n`)
  } else process.stdout.write(JSON.stringify({ meta: { count: list.length }, companies: list }, null, 2) + "\n")
  return 0
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n")
    process.exit(1)
  })
