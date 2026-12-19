# Ascend | Office validation guide

Start with the saved private pilot. The first three steps need no model. Run from Bash. Keep the original working copy, environment and benchmark outputs in place. The separate checkout avoids overwriting office-only code. Commands assume the December filenames from the recorded sessions.

## 1. Create an isolated worktree

Use a fresh shell. If the destination already exists, choose a different new directory.

```bash
OFFICE="$HOME/gg/zz/resume-gap-service"
CLOUD="$HOME/gg/zz/ascend-cloud"
cd "$OFFICE"
git status --short --branch
git fetch origin refs/heads/ascend/cloud-development-sprint
git worktree add --detach "$CLOUD" FETCH_HEAD
cd "$CLOUD"
git rev-parse HEAD
git log --oneline -12
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
```

On Python 3.12 the alternate install is `python -m pip install -r requirements-dev-py312.lock`. The portable suite has 100 explicit private-fixture skips. To run the larger suite with the existing historical files, from a fresh checkout with no verification folder run the following.

```bash
if [ -d "$OFFICE/verification" ] && [ ! -e verification ]; then
  ln -s "$OFFICE/verification" verification
  python -m pytest -q
fi
```

Check for divergent manual work before considering any integration. Inspect the printed filenames and keep differences local. The office files may include personal corrections. Do not push a directory copy or merge over them.

```bash
diff -qr --exclude=__pycache__ "$OFFICE/career_intelligence" career_intelligence
```

An exit code of one here means differences were found.

## 2. Verify the captured search offline

```bash
umask 077
OUT=$(mktemp -d "$HOME/ascend-validation-XXXXXXXX")
printf 'Private run in %s\n' "$OUT"
R="$OFFICE/benchmarks/real_resume.extracted.json"
H="$OFFICE/benchmarks/resume_retrieval_pilot.json"
C="$OFFICE/benchmarks/coderound_cache_check.json"
J="$OFFICE/submission/data/jobs.json"
python -m benchmarks.preflight_jobs "$J"
python -m benchmarks.benchmark_resume_review > "$OUT/scripted.json"
python -m career_intelligence.resume_retrieval "$R" --replay "$H" > "$OUT/replay.json" &&
python - "$OUT/replay.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(d["blocks_indexed"], len(d["queries"]))
for q in d["queries"]:
    if q["requirement"] in {"Create user flows", "Create feature requirements", "Write crisp PRDs"}:
        h = q["hybrid"][0]
        c = h["context"]
        print(q["requirement"], h["id"], c["source_ids"])
        print(c["evidence"]["quote"])
PY
```

Expect the saved 28 blocks and 39 unique queries. For both Create queries check whether the S005 hit expands to S004 and S005, with the original action intact. Check neighboring bullets and project headings. Related product work alone cannot establish PRD authorship. Old rankings have no whole-document fingerprint. The replay verifies every recorded hit and builds new spans from the supplied résumé. If verification fails, check the original version, file and splitter. Never change IDs or offsets by hand to force a pass.

## 3. Inspect requests before inference

```bash
python -m career_intelligence.semantic_review "$R" "$C" "$OUT/replay.json" \
  --jobs "$J" --dry-run > "$OUT/plan.json"
python - "$OUT/plan.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
print(r["status_counts"], len(r["attempts"]), r["unresolved_request_ids"])
PY
```

Confirm zero sent calls. The archived CodeRound comparison had 39 pending items including four from one mixed duration clause. They should be deferred for deterministic experience handling. Inspect any no_candidates or over_budget rows before sending. For pending requirements from a different comparison, generate rankings for that file first. Do not treat a missing shortlist as proof of a gap.

## 4. Check the approved office server, then test synthetic inputs

Run one workload at a time on the shared GPU. Use the existing server only if authorized for the data. The live benchmark sends synthetic data unless private inputs are explicitly provided.

```bash
read -r -p 'Approved Ollama base URL: ' OLLAMA_URL
export OLLAMA_URL
curl -fsS --max-time 10 "${OLLAMA_URL%/}/api/tags" | python -c 'import json,sys; print([m["name"] for m in json.load(sys.stdin)["models"]])'
time python -m benchmarks.benchmark_resume_review --send-to-ollama > "$OUT/live-synthetic.json"
```

Check for nomic-embed-text:v1.5 and qwen3.5:9b. Inspect false_credit, matched, protocol_failures, six labeled spans and individual decisions. The benchmark exits nonzero on failed protocols or false credit. A zero exit still needs quality review.

## 5. Compare representations and check one real claim

The next commands send private text to the configured server. Only run after checking the endpoint and permissions. New vectors reside in the private run folder. With caching on, the client still reads model metadata.

```bash
for mode in fragments bullets; do
  time python -m career_intelligence.resume_retrieval "$R" \
    --comparison "$C" --query 'Create user flows' --query 'Create feature requirements' \
    --passages "$mode" --embedding-cache-dir "$OUT/vectors" \
    > "$OUT/$mode.json" || break
done
time python -m career_intelligence.semantic_review "$R" "$C" "$OUT/bullets.json" \
  --jobs "$J" --query 'Write crisp PRDs' --send-to-ollama > "$OUT/prd.json"
python - "$OUT/prd.json" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
for row in d["reviews"]:
    print(row["status"],row["result"],row.get("explanation"))
    for key in row.get("cited_ids", []):
        print(key,row["sources"][key]["evidence"]["quote"])
PY
```

Check ownership, action, artifact, negation and exact source. A valid citation can still support the wrong conclusion. Stop the experiment and log false credit if a related bullet is treated as direct authorship. Otherwise run the full CodeRound review.

```bash
time python -m career_intelligence.semantic_review "$R" "$C" "$OUT/bullets.json" \
  --jobs "$J" --send-to-ollama > "$OUT/review.json"
python -m career_intelligence.market_snapshot --jobs "$J" --comparison "$C" \
  --resume "$R" > "$OUT/market.json"
```

The market command only prepares private JSON. It does not publish aliases or write to a database. To check the SQL in a disposable instance with PostgreSQL 16 server binaries installed, run `python -m benchmarks.check_market_sql "$(pg_config --bindir)"` as an unprivileged user. The script initializes a temporary single-user cluster. Keep sql/pilot outside automatic migrations.

## 6. Validate extraction separately

The original first résumé batch was manually repaired. Compare a new extraction with the saved one before using it for evaluation. Verify title, dates, activity type, skipped skills and linked evidence. The new recovery only handles an otherwise valid object missing activity titles. Preserve the original artifact. Cache-only comparison uses the backend URL as part of its lookup key without sending a request. An extraction code change can cause a deliberate miss.

```bash
python -m career_intelligence.extract_resume "$OFFICE/benchmarks/real_resume.txt" \
  --resume-version office-validation-v2 --send-to-ollama > "$OUT/new-resume.json"
python -m career_intelligence.compare_resume_experience "$R" \
  "$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$C")" --jobs "$J" --cache-only \
  --as-of 2026-12-15 > "$OUT/cache-only.json"
```

On a miss, continue with the saved comparison. For a deliberate fresh JD request remove --cache-only, change the destination and pass --jd-cache-dir "$OUT/new-jd-cache". A redirected empty file after a nonzero exit is not a successful report. Use a fresh OUT for each run.

## 7. Measure on unseen jobs

Use a separate private JSON array of labels. Each entry has job_id, requirement, kind (skill or capability), quote (unique exact JD span), expected and optional support (exact résumé substring required for demonstrated or partial). One label per job and query. The evaluator tests retrieval and review on supplied requirements. Measure missing JD extractions separately. Keep identical JD texts in the same split. Annotate directly supported cases, paraphrases, related-only examples, missing skills, negations and unsupported soft traits before inspecting predictions.

```bash
python -m benchmarks.benchmark_resume_review --resume "$R" --jobs "$J" \
  --labels "$OFFICE/benchmarks/review_labels.json" --passages bullets \
  --send-to-ollama > "$OUT/held-out.json"
```

Create the human labels before running step 7. Repeat with fragments and a new filename. Review top-k support, missed cases, unsupported credit, unresolved reasons and per-job elapsed time. Keep scoring unchanged while comparing retrieval approaches.
