import { describe, expect, test } from "bun:test"
import { runCLI, parseJSON } from "./helpers"
import { parseSitemap, slugParts, matchesQuery, categoryOf, htmlToText, matchesLocation, fullyDecode } from "../src/helpers"

describe("parsing (offline)", () => {
  test("parseSitemap reads loc + lastmod per <url>", () => {
    const xml = `<urlset><url><loc>https://jobs.weekday.works/soc-analyst-at-wrike-wkdyui6lc7</loc><lastmod>2026-09-18T00:00:00.000Z</lastmod></url><url><loc>https://jobs.weekday.works/wkdy93hffl</loc></url></urlset>`
    const e = parseSitemap(xml, "software_engineering")
    expect(e).toHaveLength(2)
    expect(e[0]).toMatchObject({ slug: "soc-analyst-at-wrike-wkdyui6lc7", lastmod: "2026-09-18T00:00:00.000Z" })
    expect(e[1].lastmod).toBeNull()
  })
  test("double-encoded sitemap slugs decode fully", () => {
    expect(fullyDecode("senior-software-engineer-c%2523-kafka")).toBe("senior-software-engineer-c#-kafka")
    expect(fullyDecode("devops-cloud-engineer-5%25E2%2580%259312-years")).toBe("devops-cloud-engineer-5–12-years")
    expect(fullyDecode("bad-%E0%A4")).toBe("bad-%E0%A4")
    const e = parseSitemap("<url><loc>https://jobs.weekday.works/iam-security-engineer-at-esec-forte%25c2%25ae-technologies-wkdy1</loc></url>", "x")
    expect(slugParts(e[0].slug).company).toBe("Esec Forte® Technologies")
  })
  test("slugParts and matchesQuery", () => {
    expect(slugParts("soc-analyst-at-wrike-wkdyui6lc7")).toEqual({ title: "Soc Analyst", company: "Wrike" })
    expect(slugParts("wkdy93hffl")).toEqual({ title: null, company: null })
    expect(matchesQuery("security-engineer-at-x-wkdy1", "Security Engineer")).toBe(true)
    expect(matchesQuery("security-engineer-at-x-wkdy1", "secur")).toBe(true)
    expect(matchesQuery("soc-analyst-at-x-wkdy1", "security")).toBe(false)
  })
  test("categoryOf, htmlToText, matchesLocation", () => {
    expect(categoryOf("https://jobs.weekday.works/sitemaps/jobs/data_ml_ai-0.xml")).toBe("data_ml_ai")
    expect(htmlToText("<b>Hi</b> &amp; bye<br>next")).toBe("Hi & bye\nnext")
    expect(matchesLocation("Bengaluru, Karnataka, India", "Bangalore")).toBe(true)
    expect(matchesLocation("Pune, India", "Hyderabad")).toBe(false)
  })
})

describe("CLI contract", () => {
  test("unknown flag exits 1 with JSON error on stderr", async () => {
    const r = await runCLI(["search", "--bogus", "1"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("UNKNOWN_FLAG")
    expect(r.stdout).toBe("")
  })
  test("--location with --no-enrich is rejected", async () => {
    const r = await runCLI(["search", "-l", "Pune", "--no-enrich"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ARG")
  })
  test("detail without id exits 1", async () => {
    const r = await runCLI(["detail"])
    expect(r.exitCode).toBe(1)
  })
})

describe("live smoke test", () => {
  test("search returns results with id/title/url", async () => {
    const data = parseJSON<{ results: { id: string; title: string; url: string }[] }>(
      await runCLI(["search", "-q", "security engineer", "--no-enrich", "--limit", "3"]),
    )
    expect(data.results.length).toBeGreaterThan(0)
    for (const r of data.results) {
      expect(r.id).toBeTruthy()
      expect(r.title).toBeTruthy()
      expect(r.url).toContain("jobs.weekday.works/")
    }
  })
})
