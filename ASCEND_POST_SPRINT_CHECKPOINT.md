# Ascend | Post-sprint checkpoint

19 December 2026 · [GitHub repository and isolated branch](https://github.com/tarush7/resume-gap-service/tree/ascend/cloud-development-sprint)

- Original branch `ascend-v1` at 3c72739070b662b99a8102b72f0cdcf6e597b03e.
- Immutable boundary committed as 7a7972ee9a993b8ec8869f18b3a1f45af7ad3e49, recorded at 00:39:27 IST.
- Final development branch `ascend/cloud-development-sprint`. Final implementation commit e31f02ad1faa67cd2ca0f586e20a97530695e860. Resolve the closing documentation commit with `git log -1 --format=%H -- ASCEND_POST_SPRINT_CHECKPOINT.md`. The downloadable checkpoint includes its release receipt.
- No merge. No change to main, ascend-v1, the office checkout or production data.

## Where manual development stopped

The December pilot had real saved rankings with 28 indexed résumé blocks and 39 queries. Related evidence ranked highly but the action and object of a single bullet could be split across S004 and S005. Real Qwen review of those passages was still pending. The office source was ahead of the public November contracts commit.

Autonomous work began by verifying the baseline and recording the boundary, then importing the available December code and reconciling the missing parser and unsupported-skill handling. The first new feature repaired evidence continuity.

| Area | Before | After |
|---|---|---|
| Repository | Contracts on the development branch, later work scattered | Recoverable pilot and tests on an isolated branch |
| Evidence | An action could be separated from its object | Verified contiguous spans and optional whole-bullet ranking |
| Review | Rankings and unresolved comparisons | Dry-run and opt-in Qwen review with per-item citation checks and separate output |
| Reuse | JD cache only | Cache-only JD replay and optional model-specific vector reuse |
| Evaluation | Ad hoc examples | Labeled multi-job harness, explicit false-credit and protocol metrics |
| Extraction | Manual title correction | One bounded, evidence-checked attempt to recover missing titles |
| Market demand | Agreed design | Private snapshot preparation and tested PostgreSQL pilot schema |

## Recoverable milestones

- `7a7972ee9a993b8ec8869f18b3a1f45af7ad3e49` docs: record verified pre-sprint boundary
- `e85d4eae82a15c062fcdf5c41b0b6adc2ef0d45f` chore: recover December career intelligence pilot and offline tests
- `c452c687854ae019a2d388498295617ee1b5e1e3` fix: retain wrapped bullet context for fresh and replayed resume hits
- `84cc99f5de10d6a4b729a452c2241ddd3672fa95` feat: review unresolved checks with bounded evidence-only Ollama requests
- `1f74bbd451a1744617d15d8eb02513613877cc05` feat: reuse private embedding vectors by content and Ollama model digest
- `8966646be5148ed6b1c29c7ec173b68578da4848` test: separate retrieval misses and unsupported credit across labeled jobs
- `398471e145a393a8b6521c1457d1feaa6f786048` feat: stage grounded skills and compute distinct posting demand in isolated PostgreSQL
- `d6653d524d3a479aa1e92039af60e41195a1d12b` fix: bound missing-title recovery and allow offline JD replay
- `91c5a9fde5cb98d28e821db480793ba35e0b29ae` test: preflight the full JD corpus and distinguish missing private fixtures
- `e31f02ad1faa67cd2ca0f586e20a97530695e860` feat: compare whole-bullet and fragment retrieval with stable citation IDs

## Validation and limits

The full offline suite passed 589 tests and 289 subtests. From a clean tree the portable suite passed 489 and 188 subtests, skipping 100 legacy cases that require private fixtures. The full export preflight processed 131 JDs and 5,271 evidence blocks into 289 planned requests. PostgreSQL 16.2 passed a disposable single-user check. No Nhost integration was attempted.

All new model responses and embedding benchmarks were simulated. The nine scripted outcomes verify wiring. They do not measure real accuracy, model selection or GPU latency. Saved CodeRound JD citations were checked, but the full private résumé was unavailable. Old outputs omit a whole-document fingerprint. Indentation heuristics can split or combine the wrong lines. A verified reference can still point to weak evidence. Mixed role and experience clauses are withheld, some valid skills may be withheld with them. Alias approval remains manual. Skill observations depend on available extracted groups. Production quality and worker concurrency are unverified.

## Resume on the office PC

The following commands create a separate checkout. Use a fresh path if the destination already exists. Check differences with the original office copy before integration.

```bash
OFFICE="$HOME/gg/zz/resume-gap-service"
cd "$OFFICE"
git status --short --branch
git fetch origin refs/heads/ascend/cloud-development-sprint
git worktree add --detach ../ascend-cloud FETCH_HEAD
cd ../ascend-cloud
git rev-parse HEAD
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
umask 077
OUT=$(mktemp -d "$HOME/ascend-validation-XXXXXXXX")
python -m career_intelligence.resume_retrieval \
  "$OFFICE/benchmarks/real_resume.extracted.json" \
  --replay "$OFFICE/benchmarks/resume_retrieval_pilot.json" > "$OUT/replay.json"
```

1. Inspect the two Create queries and the negative PRD example with the guide. Confirm that the expanded S005 contains the original action without a neighboring heading. Keep the office source and reports intact.
2. Run the CodeRound dry-run, then a synthetic live benchmark and a single private review. Compare both passage modes with the same model revision. Check the bounded activity repair separately.
3. Collect held-out labels, check paraphrases and false authorship, and review the mixed experience clause. Resolve extraction gaps before using the results for rankings.
4. Review Nhost schema, permissions, rollout and rollback, data retention and scheduled workflow integration before any live writes. Decide how to surface market data in the UI. Defer ranking policy changes, JD monitoring and cross-source merging.

See ASCEND_GPU_VALIDATION_GUIDE.md for complete commands, ASCEND_TEST_REPORT.md for reproducibility and ASCEND_NEXT_SESSION_CONTEXT.md for context. The legacy API still follows its original workflow.
