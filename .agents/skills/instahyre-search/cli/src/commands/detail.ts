import { SEARCH_URL, jsonFetch, toDetail, idFromInput, writeError } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const id = idFromInput(opts.id)
  if (!id) {
    writeError(`could not read an Instahyre job id from "${opts.id}"`, "BAD_ID")
    return 1
  }
  try {
    const body = await jsonFetch(`${SEARCH_URL}/${id}`)
    const job = body ? toDetail(body as Record<string, unknown>) : null
    if (!job) {
      writeError(`job ${id} not found (it may have closed)`, "NOT_FOUND")
      return 1
    }
    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"}`,
        job.companyTagline ? `"${job.companyTagline}"` : null,
        job.companySize !== null ? `Company size: ~${job.companySize} employees` : null,
        job.acceptsOutstation !== null ? `Accepts outstation candidates: ${job.acceptsOutstation ? "yes" : "no"}` : null,
        "",
        job.description || "(no description available)",
        "",
        "Note: Instahyre's full job description is only on the public page (browser needed):",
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
