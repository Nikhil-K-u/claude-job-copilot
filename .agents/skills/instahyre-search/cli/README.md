# instahyre-cli

Zero-dependency Bun CLI for Instahyre's public job-search API (India, tech roles).

```bash
bun install          # dev types only (typecheck); the CLI itself needs nothing
bun run src/cli.ts search -q "security engineer" --years 1 --format table
bun run src/cli.ts detail 433344 --format plain
bun run test
```

See `../SKILL.md` for flags and `../url-reference.md` for the endpoint notes.
Personal use only; keep volume low (the API returns HTTP 429 quickly).
