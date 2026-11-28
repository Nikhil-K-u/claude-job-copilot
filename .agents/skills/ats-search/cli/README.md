# ats-cli

Zero-dependency Bun CLI that reads companies' own career boards through the public Greenhouse / Lever / Ashby / SmartRecruiters APIs.
Tracked companies live in `../companies.json` (manage with `discover`).

```bash
bun install          # dev types only
bun run src/cli.ts search -l India -q "security,AI" --format table
bun run src/cli.ts discover "Company" --write
bun run test
```
