import { BASE_URL, textFetch, parseJobPage, writeError } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const input = opts.id.trim()
  const url = /^https?:\/\//.test(input) ? input : `${BASE_URL}/${input.replace(/^\/+/, "")}`
  if (!/^https:\/\/jobs\.weekday\.works\//.test(url)) {
    writeError(`not a Weekday job URL: "${input}"`, "BAD_ID")
    return 1
  }
  try {
    const job = parseJobPage(await textFetch(url), url)
    if (!job) {
      writeError(`no job found at ${url}`, "NOT_FOUND")
      return 1
    }
    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"} · posted ${job.date || "—"}${job.active === false ? " · EXPIRED" : ""}`,
        job.employmentType ? `Type: ${job.employmentType}` : null,
        job.minExperience !== null ? `Minimum experience: ${job.minExperience} years` : null,
        job.salary ? `Salary: ${job.salary}` : null,
        job.deadline ? `Deadline: ${job.deadline}` : null,
        job.mustHaveSkills.length ? `Must-have skills: ${job.mustHaveSkills.join(", ")}` : null,
        job.applyUrl ? `Apply / source: ${job.applyUrl}` : null,
        "",
        job.description || "(no description)",
        "",
        job.url,
      ].filter((l) => l !== null)
      process.stdout.write(lines.join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
