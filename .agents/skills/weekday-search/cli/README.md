# weekday-cli

Zero-dependency Bun CLI for Weekday (jobs.weekday.works): it searches the public sitemaps and reads job pages.

```bash
bun install          # dev types only (typecheck); the CLI itself needs nothing
bun run src/cli.ts search -q "security engineer" --jobage 14 --format table
bun run src/cli.ts detail information-security-engineer-at-bureau-wkdy23z5lk --format plain
bun run test
```

See `../SKILL.md` for flags and `../url-reference.md` for the endpoint notes. Personal use only.
