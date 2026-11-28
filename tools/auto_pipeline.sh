#!/bin/bash
# =============================================================================
# AI Job Search - Fully Automatic Pipeline
#
# Runs /scrape + /rank end to end in one command, unattended:
#   1. run_portals.py   - search every enabled portal CLI (parallel)
#   2. pool_jobs.py     - pool, dedupe, cross-listing, pre-filter
#   3. enrich_jobs.py   - fetch detail for each candidate (experience, flags)
#   4. gemini_tasks.py  - fit scoring (high/medium/low) per /scrape Step 3
#   5. pool_jobs.py     - store fits into seen_jobs.json
#   6. rank_state.py    - candidates + sweep expiry
#   7. gemini_tasks.py  - rank scoring per /rank
#   8. rank_state.py    - write scores back to seen_jobs.json
#
# Output: a ranked shortlist printed to stdout, plus state written to disk.
#
# Usage:
#   tools/auto_pipeline.sh                          # top 10 new jobs
#   tools/auto_pipeline.sh --all                    # re-rank everything unapplied
#   tools/auto_pipeline.sh --limit 30               # batch size
#   tools/auto_pipeline.sh --focus "ai security"
#   tools/auto_pipeline.sh --only linkedin-search   # scrape only one portal
#
# Exit codes: 0 success, 2 scrape issues reported but pooled anyway, 3 offline.
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Separate args meant for this wrapper from args passed through to run_portals.py.
# Flags that take a value consume the following token as well.
WRAPPER_ARGS=()
PORTAL_ARGS=()
i=1
while [ $i -le $# ]; do
  a="${!i}"
  case "$a" in
    --all) WRAPPER_ARGS+=("$a"); i=$((i+1)) ;;
    --limit|--focus)
      nxt=$((i+1))
      WRAPPER_ARGS+=("$a" "${!nxt}")
      i=$((i+2))
      ;;
    --*=*) WRAPPER_ARGS+=("$a"); i=$((i+1)) ;;
    --jobage|--only|--workers|--config|--retry-failed)
      PORTAL_ARGS+=("$a")
      nxt=$((i+1))
      if [ $nxt -le $# ]; then
        v="${!nxt}"
        case "$v" in --*) ;; *) PORTAL_ARGS+=("$v"); i=$((i+1)) ;; esac
      fi
      i=$((i+1))
      ;;
    *) PORTAL_ARGS+=("$a"); i=$((i+1)) ;;
  esac
done

RUN_DIR="job_scraper/runs/auto_$(date +%Y%m%d_%H%M%S)"
SEEN="job_scraper/seen_jobs.json"
FILTERS=".claude/skills/job-scraper/filters.json"
TODAY="$(date +%Y-%m-%d)"

mkdir -p "$RUN_DIR"

log() { echo "[auto] $*"; }

# --- Step 1: Scrape ----------------------------------------------------------
log "Step 1/8: scraping portals"
set +e
python3 tools/run_portals.py "$RUN_DIR" ${PORTAL_ARGS[@]+"${PORTAL_ARGS[@]}"}   # jobage auto: days since last scrape + 1
SCRAPE_RC=$?
set -e
if [ "$SCRAPE_RC" -eq 3 ]; then
  log "Offline at start; nothing ran. Exiting."
  exit 3
fi
if [ "$SCRAPE_RC" -eq 2 ]; then
  log "Some portal queries failed. Pooling what we have."
fi

# --- Step 2: Pool ------------------------------------------------------------
log "Step 2/8: pooling + dedupe + pre-filter"
IN=""
for p in linkedin-search freehire-search instahyre-search weekday-search ats-search; do
  case "$p" in
    linkedin-search)  IN="$IN --input linkedin-search=$RUN_DIR/li_*.json" ;;
    freehire-search)  IN="$IN --input freehire-search=$RUN_DIR/fh_*.json" ;;
    instahyre-search) IN="$IN --input instahyre-search=$RUN_DIR/ih_*.json" ;;
    weekday-search)   IN="$IN --input weekday-search=$RUN_DIR/wk_*.json" ;;
    ats-search)       IN="$IN --input ats-search=$RUN_DIR/ats.json" ;;
  esac
done
# shellcheck disable=SC2086
python3 tools/pool_jobs.py pool $IN \
  --seen "$SEEN" --filters "$FILTERS" \
  --out "$RUN_DIR/pool.json" \
  --enrich-out "$RUN_DIR/enrich_in.json"

# --- Step 3: Enrich ----------------------------------------------------------
log "Step 3/8: enriching candidates (experience, flags, detail fetch)"
python3 tools/enrich_jobs.py "$RUN_DIR/enrich_in.json" --workers 4 > "$RUN_DIR/enriched.json"

# --- Step 4: Fit scoring -----------------------------------------------------
log "Step 4/8: fit scoring (gemini -> claude fallback)"
python3 tools/gemini_tasks.py fit "$RUN_DIR/enriched.json" \
  --out "$RUN_DIR/fits.json" --details "$RUN_DIR/fits_details.json" --workers 3

# --- Step 5: Store -----------------------------------------------------------
log "Step 5/8: storing fits into seen_jobs.json"
python3 tools/pool_jobs.py store \
  --pool "$RUN_DIR/pool.json" --enriched "$RUN_DIR/enriched.json" \
  --fits "$RUN_DIR/fits.json" --date "$TODAY" --seen "$SEEN" --filters "$FILTERS"

# --- Step 6: Rank candidate selection ---------------------------------------
log "Step 6/8: selecting rank candidates"
python3 tools/rank_state.py candidates --limit 10 ${WRAPPER_ARGS[@]+"${WRAPPER_ARGS[@]}"} > "$RUN_DIR/rank_candidates.json"
python3 -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1]))['selected']))" "$RUN_DIR/rank_candidates.json" > "$RUN_DIR/rank_in.json"

# --- Step 7: Enrich for rank -------------------------------------------------
log "Step 7/8: enriching rank candidates (posting text fetch)"
python3 tools/enrich_jobs.py "$RUN_DIR/rank_in.json" --workers 4 > "$RUN_DIR/rank_enriched.json"

# --- Step 8: Rank scoring ----------------------------------------------------
log "Step 8/8: ranking (gemini -> claude fallback)"
python3 tools/gemini_tasks.py rank "$RUN_DIR/rank_enriched.json" --out "$RUN_DIR/rank_results.json" --workers 3

# --- Write results back to state ---------------------------------------------
log "Writing rank results back to seen_jobs.json"
python3 tools/rank_state.py apply --results "$RUN_DIR/rank_results.json"

log "Done. Pipeline complete."
