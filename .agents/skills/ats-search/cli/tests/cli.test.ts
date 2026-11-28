import { describe, expect, test } from "bun:test"
import { runCLI, parseJSON } from "./helpers"
import { fromGreenhouse, fromLever, fromAshby, fromSmartRecruiters, fromWorkday, workdayAgeDays, parseWorkdayUrl, titleFilter, matchesLocation, parseJobUrl, slugCandidates, fromIcimsSitemap, icimsLocations, parseIcimsUrl, fromOracle, fromEightfold, fromAmazon, amazonCountry } from "../src/helpers"

const C = (ats: any) => ({ name: "Acme", ats, slug: "acme" })

describe("normalizers (offline)", () => {
  test("greenhouse", () => {
    const j = fromGreenhouse({ id: 7, title: "Security Engineer", absolute_url: "https://x/7", location: { name: "Bengaluru" }, first_published: "2026-09-01T00:00:00Z", content: "&lt;p&gt;Hi &amp;amp; bye&lt;/p&gt;" }, C("greenhouse"))
    expect(j).toMatchObject({ id: "greenhouse:acme:7", location: "Bengaluru", date: "2026-09-01", description: "Hi & bye" })
  })
  test("lever folds allLocations", () => {
    const j = fromLever({ id: "u1", text: "SDE", hostedUrl: "https://jobs.lever.co/acme/u1", createdAt: Date.parse("2026-09-02"), categories: { location: "Pune", allLocations: ["Pune", "Bangalore"] } }, C("lever"))
    expect(j).toMatchObject({ location: "Pune; Bangalore", date: "2026-09-02" })
  })
  test("ashby folds secondaryLocations", () => {
    const j = fromAshby({ id: "a1", title: "AI Engineer", jobUrl: "https://jobs.ashbyhq.com/acme/a1", location: "Bengaluru", secondaryLocations: [{ location: "Remote" }], publishedAt: "2026-09-03T10:00:00Z" }, C("ashby"))
    expect(j).toMatchObject({ location: "Bengaluru; Remote", date: "2026-09-03" })
  })
  test("smartrecruiters location + remote", () => {
    const j = fromSmartRecruiters({ id: "9", name: "SOC Analyst", location: { city: "Hyderabad", country: "in", remote: true }, releasedDate: "2026-09-04T00:00:00Z" }, C("smartrecruiters"))
    expect(j).toMatchObject({ location: "Hyderabad, India (Remote)", url: "https://jobs.smartrecruiters.com/acme/9" })
  })
  test("workday: multi-city label keeps the server-side location match; age labels", () => {
    const c = { name: "NVIDIA", ats: "workday" as const, slug: "nvidia", instance: "wd5", site: "Ext" }
    const j = fromWorkday({ title: "Cyber Security Analyst", externalPath: "/job/India-Bengaluru/Cyber-Security-Analyst_JR1", locationsText: "2 Locations", postedOn: "Posted 30+ Days Ago" }, c, "India")
    expect(j).toMatchObject({ id: "workday:nvidia.wd5/Ext/job/India-Bengaluru/Cyber-Security-Analyst_JR1", location: "2 Locations", date: null, url: "https://nvidia.wd5.myworkdayjobs.com/Ext/job/India-Bengaluru/Cyber-Security-Analyst_JR1", postedLabel: "Posted 30+ Days Ago" })
    expect(workdayAgeDays("Posted Today")).toBe(0)
    expect(workdayAgeDays("Posted Yesterday")).toBe(1)
    expect(workdayAgeDays("Posted 12 Days Ago")).toBe(12)
    expect(workdayAgeDays("Posted 30+ Days Ago")).toBeNull()
  })
  test("workday URL parsing (with and without locale)", () => {
    expect(parseWorkdayUrl("https://crowdstrike.wd5.myworkdayjobs.com/en-US/crowdstrikecareers/job/India---Bangalore/X_R1")).toEqual({ tenant: "crowdstrike", instance: "wd5", site: "crowdstrikecareers", path: "/job/India---Bangalore/X_R1" })
    expect(parseWorkdayUrl("https://visa.wd5.myworkdayjobs.com/Visa")?.path).toBeNull()
    expect(parseJobUrl("https://visa.wd5.myworkdayjobs.com/Visa/job/IN---Bengaluru-India/SE_REF1")).toEqual({ ats: "workday", slug: "visa", jobId: "wd5|Visa|/job/IN---Bengaluru-India/SE_REF1" })
    expect(parseJobUrl("workday:visa.wd5/Visa/job/IN---Bengaluru-India/SE_REF1")?.jobId).toBe("wd5|Visa|/job/IN---Bengaluru-India/SE_REF1")
  })
  test("malformed posting returns null", () => {
    expect(fromGreenhouse({ title: "no id" }, C("greenhouse"))).toBeNull()
  })
  test("icims: sitemap cards (slug title, lastmod date) and JSON-LD locations", () => {
    const c = { name: "Atlassian", ats: "icims" as const, slug: "careers-apac-atlassian" }
    const xml = `<urlset><url><loc>https://careers-apac-atlassian.icims.com/jobs/intro</loc></url><url><loc>https://careers-apac-atlassian.icims.com/jobs/25540/backend-software-engineer%2c-ii/job</loc><lastmod>2026-10-02T15:55:02-04:00</lastmod></url><url><loc>https://careers-apac-atlassian.icims.com/jobs/26643/security-testing-engineer---penetration-tester/job</loc></url></urlset>`
    const cards = fromIcimsSitemap(xml, c)
    expect(cards).toHaveLength(2)
    expect(cards[0]).toMatchObject({ id: "icims:careers-apac-atlassian:25540", title: "backend software engineer, ii", date: "2026-10-02", location: null, url: "https://careers-apac-atlassian.icims.com/jobs/25540/backend-software-engineer%2c-ii/job" })
    expect(cards[1].title).toBe("security testing engineer - penetration tester")
    expect(icimsLocations({ jobLocationType: "TELECOMMUTE", jobLocation: [{ address: { addressLocality: "Bengaluru", addressCountry: "IN" } }] })).toBe("Bengaluru, India (Remote)")
    expect(icimsLocations({ jobLocation: { address: { addressLocality: "UNAVAILABLE", addressCountry: "IN" } } })).toBe("India")
    expect(parseIcimsUrl("https://careers-apac-atlassian.icims.com/jobs/27580/software-engineer/job")).toEqual({ slug: "careers-apac-atlassian", jobId: "27580" })
    expect(parseJobUrl("https://careers-apac-atlassian.icims.com/jobs/27580/software-engineer/job")).toEqual({ ats: "icims", slug: "careers-apac-atlassian", jobId: "27580" })
    expect(parseJobUrl("icims:careers-apac-atlassian:27580")?.ats).toBe("icims")
  })
})

describe("filters (offline)", () => {
  test("short keywords match whole words only", () => {
    const f = titleFilter("AI,SOC", undefined)
    expect(f("AI Engineer")).toBe(true)
    expect(f("Maintenance Engineer")).toBe(false)
    expect(f("SOC Analyst L1")).toBe(true)
    expect(f("Social Media Manager")).toBe(false)
  })
  test("exclude wins", () => {
    const f = titleFilter("security", "Senior,Lead")
    expect(f("Security Engineer")).toBe(true)
    expect(f("Senior Security Engineer")).toBe(false)
  })
  test("India is a whole word: Indiana and Indianapolis are not India", () => {
    expect(matchesLocation("Indiana - Indianapolis", "India")).toBe(false)
    expect(matchesLocation("California - San Francisco; Indiana - Indianapolis", "India")).toBe(false)
    expect(matchesLocation("IN - Bengaluru, India", "India")).toBe(true)
    expect(matchesLocation("6 Locations", "India")).toBe(false)
  })
  test("India matches cities", () => {
    expect(matchesLocation("Bangalore, IND", "India")).toBe(true)
    expect(matchesLocation("Hyderabad", "india")).toBe(true)
    expect(matchesLocation("Remote - US", "India")).toBe(false)
  })
  test("parseJobUrl + slugCandidates", () => {
    expect(parseJobUrl("https://job-boards.greenhouse.io/gleanwork/jobs/4712438005")).toEqual({ ats: "greenhouse", slug: "gleanwork", jobId: "4712438005" })
    expect(parseJobUrl("https://jobs.ashbyhq.com/sarvam/0f2c9a9e-1111-2222-3333-444455556666")?.ats).toBe("ashby")
    expect(parseJobUrl("https://example.com/job/1")).toBeNull()
    expect(slugCandidates("Arctic Wolf")).toEqual(["arcticwolf", "arctic-wolf", "arctic"])
  })
})

describe("CLI contract", () => {
  test("unknown flag exits 1 with JSON error", async () => {
    const r = await runCLI(["search", "--bogus", "1"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("UNKNOWN_FLAG")
    expect(r.stdout).toBe("")
  })
  test("detail rejects non-ATS URLs", async () => {
    const r = await runCLI(["detail", "https://example.com/jobs/1"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ID")
  })
})

describe("oracle / eightfold / amazon normalizers (offline)", () => {
  test("oracle builds the candidate-experience URL and folds secondary locations", () => {
    const c = { name: "JPMorgan Chase", ats: "oracle" as const, slug: "jpmc.fa.oraclecloud.com", site: "CX_1001" }
    const j = fromOracle({ Id: "210795350", Title: "Software Engineer I", PrimaryLocation: "Hyderabad, Telangana, India", secondaryLocations: [{ Name: "Bengaluru, Karnataka, India" }], PostedDate: "2026-10-06", ShortDescriptionStr: "<p>Build &amp; ship</p>" }, c)
    expect(j).toMatchObject({ id: "oracle:jpmc.fa.oraclecloud.com/CX_1001/210795350", location: "Hyderabad, Telangana, India; Bengaluru, Karnataka, India", date: "2026-10-06", url: "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210795350", description: "Build & ship" })
  })
  test("eightfold converts epoch-seconds postedTs and joins locations", () => {
    const c = { name: "Microsoft", ats: "eightfold" as const, slug: "apply.careers.microsoft.com", site: "microsoft.com" }
    const j = fromEightfold({ id: 1234567890123456, name: "Software Engineer", locations: ["India, Telangana, Hyderabad"], postedTs: 1791261142, positionUrl: "/careers/job/1234567890123456" }, c)
    expect(j).toMatchObject({ id: "eightfold:apply.careers.microsoft.com/1234567890123456", location: "India, Telangana, Hyderabad", url: "https://apply.careers.microsoft.com/careers/job/1234567890123456" })
    expect(j!.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })
  test("amazon appends the country name so matchesLocation sees India", () => {
    const j = fromAmazon({ id: "x", id_icims: "10568545", title: "Software Dev Engineer, Alexa AI", job_path: "/en/jobs/10568545/sde", normalized_location: "Bengaluru, Karnataka, IND", country_code: "IND", posted_date: "October  4, 2026", company_name: "Amazon Dev Center India - Hyderabad" }, { name: "Amazon", ats: "amazon" as const, slug: "amazon" })
    expect(j).toMatchObject({ id: "amazon:10568545", location: "Bengaluru, Karnataka, IND, India", date: "2026-10-04", url: "https://www.amazon.jobs/en/jobs/10568545/sde" })
    expect(matchesLocation(j!.location, "India")).toBe(true)
  })
  test("amazonCountry maps India and its cities, nothing else", () => {
    expect(amazonCountry("India")).toBe("IND")
    expect(amazonCountry("Hyderabad")).toBe("IND")
    expect(amazonCountry("Berlin")).toBeNull()
    expect(amazonCountry(undefined)).toBeNull()
  })
})

describe("live smoke test", () => {
  test("search one tracked company returns results with id/title/url", async () => {
    const data = parseJSON<{ results: { id: string; title: string; url: string }[] }>(await runCLI(["search", "-c", "Glean", "--limit", "3"]))
    expect(data.results.length).toBeGreaterThan(0)
    for (const r of data.results) {
      expect(r.id).toStartWith("greenhouse:gleanwork:")
      expect(r.title).toBeTruthy()
      expect(r.url).toStartWith("https://")
    }
  })
})
