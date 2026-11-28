# Template: jake-one-page

- **Type:** CV
- **Source extension:** .tex
- **Engine/toolchain:** pdflatex
- **Page limit:** 1 page(s)
- **Fonts:** Computer Modern (TeX default; ships with every TeX distribution, nothing to install)
- **Class/packages:** article + latexsym, fullpage, titlesec, marvosym, color, enumitem, hyperref, fancyhdr, babel, tabularx, glyphtounicode (all standard)

## Compile command

    cd cv && rm -f <file>.pdf && mkdir -p build && pdflatex -interaction=nonstopmode -output-directory=build <file>.tex && mv build/<file>.pdf ./

## Style rules

- Jake's Resume layout: centered small-caps name, one contact line separated by `$|$`, small-caps section headings with a full-width rule.
- Section order: Summary (optional, 2-3 lines) -> Technical Skills -> Experience -> Key Projects -> Certifications -> Education. For AI/security roles, Key Projects may move above Experience only if the project is the strongest evidence for the posting.
- Experience bullets: `\resumeItem{\textbf{Theme:} sentence with a metric.}` - a bold 2-3 word theme label, then one or two lines. 3 bullets for the current role, 2 for older roles.
- Projects: `\resumeProjectHeading{\textbf{Name} $|$ \emph{tech stack}}{}` then 2-3 `\resumeItem`s.
- Skills are one block with bold category labels separated by `\\`; reorder categories and items so the posting's keywords come first.
- US Letter paper, 11pt, 0.5in extra margins trimmed - do not shrink the font or margins to force a fit; cut lower-relevance lines instead.
- No colors, no icons, single column (ATS-safe).

## Known pitfalls

- **pdflatex only.** `\pdfgentounicode=1` is a pdflatex primitive; lualatex/xelatex fail on it. It is also what gives the PDF a clean, ATS-readable text layer - keep it.
- **Dates:** use a single ASCII hyphen in date fields (`Aug 2025 - Feb 2026`), never `--`: LaTeX renders `--` as an en-dash that some ATS parsers (e.g. Workday) fail to split into a range.
- **Escape `&`, `%`, `#`, `$`, `_`** everywhere. `%` fails silently (the rest of the line vanishes). `&` inside `\resumeSubheading` breaks the `tabular*` alignment loudly.
- **Hard 1 page.** `\raggedbottom` hides overflow until compile - always check the page count in the pdflatex output. Never use `\needspace` / `\enlargethispage` tricks here; cut content.
- `\resumeSubheading` takes exactly 4 arguments: {Company}{Location}{Title}{Dates}.
