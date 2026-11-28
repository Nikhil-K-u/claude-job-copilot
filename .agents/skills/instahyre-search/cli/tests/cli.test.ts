import { describe, expect, test } from "bun:test"
import { runCLI, parseJSON } from "./helpers"
import { parseSearch, matchesLocation, idFromInput } from "../src/helpers"

describe("parsing (offline)", () => {
  test("parseSearch normalises records and skips malformed ones", () => {
    const { cards, total } = parseSearch({
      meta: { total_count: 2 },
      objects: [
        { id: 1, title: "Security Engineer", locations: "Bangalore,Hyderabad", employer: { company_name: "Acme" }, public_url: "https://www.instahyre.com/job-1-x/", keywords: ["SIEM"] },
        { title: "no id" },
      ],
    })
    expect(total).toBe(2)
    expect(cards).toHaveLength(1)
    expect(cards[0]).toMatchObject({ id: "1", company: "Acme", location: "Bangalore, Hyderabad", date: null })
  })
  test("location aliases", () => {
    const c = { id: "1", title: "t", company: null, location: "Bangalore, Work From Home", date: null, url: "u", keywords: [] }
    expect(matchesLocation(c, "Bengaluru")).toBe(true)
    expect(matchesLocation(c, "remote")).toBe(true)
    expect(matchesLocation(c, "Pune")).toBe(false)
  })
  test("idFromInput", () => {
    expect(idFromInput("433344")).toBe("433344")
    expect(idFromInput("https://www.instahyre.com/job-433344-python-developer-at-x/")).toBe("433344")
    expect(idFromInput("nope")).toBeNull()
  })
})

describe("CLI contract", () => {
  test("unknown flag exits 1 with JSON error on stderr", async () => {
    const r = await runCLI(["search", "--jobage", "14"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("UNKNOWN_FLAG")
    expect(r.stdout).toBe("")
  })
  test("detail without id exits 1", async () => {
    const r = await runCLI(["detail"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("NO_ID")
  })
})

describe("live smoke test", () => {
  test("search returns results with id/title/url", async () => {
    const data = parseJSON<{ results: { id: string; title: string; url: string }[] }>(
      await runCLI(["search", "-q", "security engineer", "--limit", "3"]),
    )
    expect(data.results.length).toBeGreaterThan(0)
    for (const r of data.results) {
      expect(r.id).toBeTruthy()
      expect(r.title).toBeTruthy()
      expect(r.url).toContain("instahyre.com")
    }
  })
})
