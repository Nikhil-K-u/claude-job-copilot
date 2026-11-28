import { jsonFetch, loadCompanies, parseJobUrl, htmlToText, fetchIcimsPosting, icimsLocations, fromGreenhouse, fromLever, fromAshby, fromSmartRecruiters, writeError, type Company, type JobCard } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const ref = parseJobUrl(opts.id)
  if (!ref) {
    writeError(`not a recognised Greenhouse/Lever/Ashby/SmartRecruiters/Workday/iCIMS job URL or id: "${opts.id}"`, "BAD_ID")
    return 1
  }
  let tracked: Company | undefined
  try {
    tracked = loadCompanies().find((x) => x.ats === ref.ats && x.slug.toLowerCase() === ref.slug.toLowerCase())
  } catch {
    // companies.json unreadable - fall back to the slug
  }
  const c: Company = { name: tracked?.name ?? ref.slug, ats: ref.ats, slug: ref.slug }
  const slug = encodeURIComponent(ref.slug)
  const jid = encodeURIComponent(ref.jobId)
  try {
    let job: JobCard | null = null
    let extra: Record<string, unknown> = {}
    if (ref.ats === "greenhouse") {
      const j = (await jsonFetch(`https://boards-api.greenhouse.io/v1/boards/${slug}/jobs/${jid}`)) as any
      job = j ? fromGreenhouse(j, c) : null
      if (j) extra = { company: j.company_name ?? null }
    } else if (ref.ats === "lever") {
      const j = (await jsonFetch(`https://api.lever.co/v0/postings/${slug}/${jid}`)) as any
      job = j ? fromLever(j, c) : null
      if (j) {
        const lists = Array.isArray(j.lists) ? j.lists.map((l: any) => `${l.text}\n${htmlToText(l.content ?? "")}`).join("\n\n") : ""
        extra = { description: [j.descriptionPlain, lists, j.additionalPlain].filter(Boolean).join("\n\n"), commitment: j.categories?.commitment ?? null, workplaceType: j.workplaceType ?? null }
      }
    } else if (ref.ats === "ashby") {
      const b = (await jsonFetch(`https://api.ashbyhq.com/posting-api/job-board/${slug}?includeCompensation=true`)) as any
      const j = b && Array.isArray(b.jobs) ? b.jobs.find((x: any) => x.id === ref.jobId) : null
      job = j ? fromAshby(j, c) : null
      if (j) extra = { employmentType: j.employmentType ?? null, workplaceType: j.workplaceType ?? null, compensation: j.compensation?.compensationTierSummary ?? null }
    } else if (ref.ats === "icims") {
      const jp = await fetchIcimsPosting(ref.slug, ref.jobId)
      if (jp && jp.title) {
        job = {
          id: `icims:${ref.slug}:${ref.jobId}`,
          title: jp.title,
          company: tracked?.name ?? jp.hiringOrganization?.name ?? ref.slug,
          location: icimsLocations(jp),
          date: typeof jp.datePosted === "string" ? jp.datePosted.slice(0, 10) : null,
          url: typeof jp.url === "string" ? jp.url : `https://${ref.slug}.icims.com/jobs/${ref.jobId}/job`,
          ats: "icims",
          description: typeof jp.description === "string" ? htmlToText(jp.description) : null,
        }
        extra = { employmentType: jp.employmentType ?? null, workplaceType: jp.jobLocationType ?? null, deadline: typeof jp.validThrough === "string" ? jp.validThrough.slice(0, 10) : null }
      }
    } else if (ref.ats === "workday") {
      const [instance, site, path] = ref.jobId.split("|")
      const origin = `https://${ref.slug}.${instance}.myworkdayjobs.com`
      let d: any = null
      try {
        d = await jsonFetch(`${origin}/wday/cxs/${slug}/${encodeURIComponent(site)}${path}`)
      } catch (e) {
        // Workday answers 403 (not 404) for a closed or unpublished posting.
        if (!(e instanceof Error && e.message.includes("403"))) throw e
      }
      const i = d?.jobPostingInfo
      if (i && i.title) {
        const locs = [i.location, ...(Array.isArray(i.additionalLocations) ? i.additionalLocations : [])].filter(Boolean)
        job = {
          id: `workday:${ref.slug}.${instance}/${site}${path}`,
          title: i.title,
          company: tracked?.name ?? d?.hiringOrganization?.name ?? ref.slug,
          location: locs.join("; ") || null,
          date: typeof i.startDate === "string" ? i.startDate.slice(0, 10) : null,
          url: i.externalUrl ?? `${origin}/${site}${path}`,
          ats: "workday",
          description: typeof i.jobDescription === "string" ? htmlToText(i.jobDescription) : null,
        }
        extra = { employmentType: i.timeType ?? null, reqId: i.jobReqId ?? null, canApply: i.canApply ?? null }
      }
    } else {
      const j = (await jsonFetch(`https://api.smartrecruiters.com/v1/companies/${slug}/postings/${jid}`)) as any
      job = j ? fromSmartRecruiters(j, c) : null
      if (j) {
        const s = j.jobAd?.sections ?? {}
        const text = ["companyDescription", "jobDescription", "qualifications", "additionalInformation"]
          .map((k) => (s[k]?.text ? `${s[k].title ?? k}\n${htmlToText(s[k].text)}` : "")).filter(Boolean).join("\n\n")
        extra = { company: j.company?.name ?? null, description: text || null, experienceLevel: j.experienceLevel?.label ?? null, employmentType: j.typeOfEmployment?.label ?? null }
      }
    }
    if (!job) {
      writeError(`job ${opts.id} not found - it may have closed`, "NOT_FOUND")
      return 1
    }
    const out = { ...job, ...Object.fromEntries(Object.entries(extra).filter(([, v]) => v !== null && v !== undefined && v !== "")) }
    if (opts.format === "plain") {
      const o = out as Record<string, any>
      const meta = ["employmentType", "commitment", "workplaceType", "experienceLevel", "compensation", "reqId"].filter((k) => o[k]).map((k) => `${k}: ${o[k]}`)
      process.stdout.write([o.title, `${o.company || "—"} · ${o.location || "—"} · posted ${o.date || "—"}`, ...meta, "", o.description || "(no description)", "", o.url].join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(out, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
