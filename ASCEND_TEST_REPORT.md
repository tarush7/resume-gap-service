# Ascend | Verification report

Tested implementation `e31f02ad1faa67cd2ca0f586e20a97530695e860` on Linux with Python 3.12.16. The final documentation commit changes no executable code. No live Ollama requests, GPU measurements, Nhost sessions or workflow deployments.

## Regression results

| Run | Passed | Skipped | Passed subtests | Seconds |
|---|---:|---:|---:|---:|
| Recovered December implementation, local historical fixtures | 516 | 0 | 289 | 10.55 |
| Release implementation, same fixtures | 589 | 0 | 289 | 9.80 |
| Portable tree, no private inputs | 489 | 100 | 188 | 5.18 |
| Fresh Python 3.12 environment from the lockfile, portable tree | 489 | 100 | 188 | 5.87 |

All rows above used `python -m pytest -q`. Counts are separate runs. Subtests are reported separately. Both environments passed pip check. The release also passed bytecode compilation of career_intelligence and benchmarks. No test retries were counted as additional successes.

A clean export initially had 100 FileNotFound errors. Four older remediation tests and 96 persistence/cache tests depend on captured verification data excluded from Git. The portable suite now skips these explicitly when the whole verification directory is absent. The complete suite ran with privately retained files. A partially present directory still surfaces missing data. The historical tests use mocked providers. Pytest injects inert legacy service settings.

## What ran on real saved data

- The preflight reconstructed all 131 original JDs including 124 distinct description texts. It verified 487 sections, 285 batches, 5,271 blocks in order, exact offsets and 289 serialized requests. Maximum estimated input was 2,406 tokens. The older recorded estimate was 2,354. The recovered requests include later instructions and degree pathways. These are estimates, never measured Qwen usage.
- Saved CodeRound comparison outputs matched the JD spans in the job export. All 39 pending entries found a query in the combined ranking export. Four entries shared a duration and role clause. The market adapter retained six literal candidate labels and rejected fourteen. A literal label such as a personality trait still needs approval.
- The real ranking report contains 28 indexed blocks but only 23 unique returned snippets. Six of seven selected neighboring pairs joined in isolated tests that used a simulated two-newline separator. The seventh remained separate after a terminal period. The command for full replay requires the office résumé to recover exact missing text and separators. No reconstruction was passed off as the actual résumé.

## What used simulated providers

The two modes of `python -m benchmarks.benchmark_resume_review` used the same nine scripted decisions over three synthetic jobs. Six checks carried a supporting-span label, including related and negative evidence. The other three contribute to decision checks only.

| Search method | Raw anchor hits out of 6 | Expanded hits out of 6 |
|---|---:|---:|
| Lexical | 4 | 5 |
| Scripted vector | 5 | 6 |
| Combined | 5 | 6 |

Three scripted review calls returned four demonstrated, one partial, two not evidenced, one review and one unknown. All nine matched the script. An additional test deliberately credited PRD authorship for review-only evidence and detected one false credit. The synthetic vectors encode example relationships. These numbers test the benchmark itself and cannot establish model accuracy or a benefit of vector search.

Tests also checked stale offsets, duplicate IDs, Unicode and line endings, whole-bullet anchor identity, model revision changes, corrupt caches, missing titles, incomplete and malformed model output, wrong item counts, cross-item citations, negation, over-budget requests, timeouts and unchanged fit. The integration test passed a simulated résumé through extraction and one title repair, calculated nine months, replayed a JD cache, verified SQL and produced separate review and market results.

## Database verification

Ran `python -m benchmarks.check_market_sql` with PostgreSQL 16.2 binaries in a temporary single-user cluster. The default server wrapper could not open a Unix socket. Single-user mode required no socket or remote connection. Two imports produced two SQL postings across three eligible records (66.67%). One incomplete and one unprocessed job were excluded. Duplicate mentions, aliases, uniqueness, new approvals, empty denominators, missing résumé, title/source/date filtering and invalid snapshot rejection were exercised. This is a disposable pilot schema. Nhost permissions, concurrent writers, Hasura metadata and production performance remain untested.

## Release boundaries

The public export excludes private fixtures, captured model replies, full résumé and live credentials. Historical Git content predating the sprint is unchanged. The local office tree was unavailable. Compare before integrating. Follow ASCEND_GPU_VALIDATION_GUIDE.md for the first live measurements.
