# Ascend | Autonomous development ledger

Branch `ascend/cloud-development-sprint`. Each entry is written with its milestone. A tree or commit ID in a subsequent entry identifies the preceding checkpoint. All inference during the sprint uses fixtures. Local shell commands use the isolated environment's Python.

## Boundary · 7a7972ee9a993b8ec8869f18b3a1f45af7ad3e49

Created ASCEND_PRE_SPRINT_CHECKPOINT.md after verifying 51 Git blobs, tree and commit against upstream ascend-v1. No runtime change. Pre-sprint SHA-256 f510876db588f7b275aff523bc3535208caa4ffaf8700dae03d1cd297fb6d81d. Next recover later pilot code.

## M0 · Recover December pilot · checkpoint "chore: recover December career intelligence pilot and offline tests"

- Added career_intelligence/{document_processing,source_index,extraction_planner,extraction_transport,extraction_engine,semantic_validation,degree_pathways,job_extraction_cache,resume_timeline,experience_fit,skill_fit,fit_score,capability_fit,pilot_feature_requirements,compare_resume_experience,extract_resume,resume_retrieval,response_protocol}.py. Recovered benchmarks/{benchmark_extraction_semantics,replay_healthcare_extraction}.py and root tests for document processing, indexing, planner, transport, engine, engine semantics and semantic validation. Recreated response_protocol.py and its seven tests from observed behavior. Adapted extract_resume.py to quarantine unsupported skills and flag incomplete extraction. Personal replay overrides remain private.
- Updated .gitignore, pytest.ini, requirements.txt and requirements-dev.txt. Pinned markdown-it-py 4.2.0, semchunk 4.1.1 and pytest 9.2.0. Kept legacy environments and data separate. The two ignored experiment directories contain duplicate tests.
- pip check passed. Initial collection needed legacy environment settings. With inert values and historical fixtures restored locally, python -m pytest -q passed 516 tests and 289 subtests in 10.55s. No live inference. Office differences still need reconciliation. Next repair wrapped evidence without changing rankings.

## M1 · Evidence continuity · checkpoint "fix: retain wrapped bullet context for fresh and replayed resume hits"

M0 committed as e85d4eae82a15c062fcdf5c41b0b6adc2ef0d45f. Added career_intelligence/retrieval_context.py and test_retrieval_context.py, extended resume_retrieval.py. No dependencies. Preserve each rank, snippet and offset, add validated context, member IDs and a document fingerprint. Replay verifies the old hits before rebuilding contexts. Old reports cannot authenticate unseen text.

python -m pytest -q test_retrieval_context.py initially failed on an indented Skills heading. Reused the section vocabulary. All 22 passed in 0.39s. Locally checked seven pairs of saved pilot snippets with a simulated blank-line gap. Six linked, the sentence-ending pair stayed separate. These are fragment tests only. Full private replay and evaluation of weak or inconsistent indentation remain pending. No GPU needed for replay. Next implement a separate semantic review report.

## M2 · Grounded review · checkpoint "feat: review unresolved checks with bounded evidence-only Ollama requests"

M1 committed as c452c687854ae019a2d388498295617ee1b5e1e3. Added career_intelligence/semantic_review.py and test_semantic_review.py. No new dependencies. Validate the JD quote against its original offsets and every résumé hit against the selected document. Reuse the planner budget, existing sender and complete-response parser. Keep per-item evidence permissions, abstentions and failures explicit. No change to weighted scoring. No automatic retries or external calls in dry-run.

python -m pytest -q test_semantic_review.py passed 21 tests in 0.45s. Simulated replies exercised a successful wrapped citation, cross-item rejection, invalid schema, incomplete and truncated replies, timeout isolation, bad inputs and budget deferral. pip check passed. Citation validity establishes provenance only. Live semantic correctness, prompt calibration and GPU timings remain open. Next reuse embeddings and test rankings on multiple jobs.

## M3 · Reuse vectors · checkpoint "feat: reuse private embedding vectors by content and Ollama model digest"

M2 committed as 84cc99f5de10d6a4b729a452c2241ddd3672fa95. Added career_intelligence/embedding_cache.py and test_embedding_cache.py, refactored resume_retrieval.py to share the Ollama embedding client. No new dependencies. The optional directory stores checksummed numeric arrays only, with private atomic files. Keys include exact prefixed input, backend, tag and digest so identical blocks can be reused across versions. Treat vectors as sensitive. With caching enabled the server must expose /api/tags.

python -m pytest -q test_embedding_cache.py test_semantic_review.py test_retrieval_context.py passed 52 tests in 0.50s. Mocked HTTP tests observed 32+1 inputs, zero repeated embedding calls and 32+1 after a model change. No live speed claim. Next benchmark retrieval and review across multiple JDs.

## M4 · Cross-job evaluation · checkpoint "test: separate retrieval misses and unsupported credit across labeled jobs"

M3 committed as 1f74bbd451a1744617d15d8eb02513613877cc05. Added benchmarks/benchmark_resume_review.py and test_benchmark_resume_review.py. No new dependencies. Reuse the actual retrieval and review paths. Separate raw and contextual span hits, rank, false demonstrated claims, unsupported citations and protocol failures. The optional private label set requires explicit live opt-in and verified source quotes.

python -m pytest -q test_benchmark_resume_review.py passed 4 tests in 0.28s. python -m benchmarks.benchmark_resume_review exercised three synthetic jobs with nine scripted outcomes. Six labeled spans, four raw and five expanded lexical hits, five raw and six expanded hybrid hits. All nine scripted outcomes matched. Injecting unsupported PRD authorship raised false credit to one. This validates the evaluator, not model accuracy. Next test a staged skill registry and distinct-job analytics without connecting to Nhost.

## M5 · Market observations · checkpoint "feat: stage grounded skills and compute distinct posting demand in isolated PostgreSQL"

M4 committed as 8966646be5148ed6b1c29c7ec173b68578da4848. Added career_intelligence/market_snapshot.py, sql/pilot/004_skill_market.sql, benchmarks/check_market_sql.py and test_market_snapshot.py. No runtime dependency. Separate opt-in schema, approved aliases, unmatched term list, auditable mentions and distinct job and résumé links. Filters use exact title, source and half-open time windows. Missing profiles and empty denominators yield null. The adapter accepts existing comparison files. It intentionally withholds illustrative or ambiguous duration terms and ignores score outcomes. Only the two aliases already in skill_fit are seeded.

Six Python tests passed in 0.23s. Local socket creation was unavailable. Ran python -m benchmarks.check_market_sql with PostgreSQL 16.2 binaries from an isolated pgserver 0.1.4 install in single-user mode. MARKET_OK after two imports, 10 repeated mentions plus an alias, 2/3 eligible jobs requiring SQL, 1 incomplete, 1 unprocessed, filtered demand, alias collision rejection, new registration and missing profile checks. No Nhost connection. Human curation, locale normalization and deployment review still required. No GPU required for these checks. Next verify the complete pilot, packaging and offline reproducibility.

## M6 · Pilot continuity · checkpoint "fix: bound missing-title recovery and allow offline JD replay"

M5 committed as 398471e145a393a8b6521c1457d1feaa6f786048. Updated career_intelligence/{extract_resume,job_extraction_cache,compare_resume_experience}.py, added test_pilot_integration.py. No new dependencies. The office pilot used named manual corrections. An object response missing activity titles now gets at most one focused Qwen repair per batch. Only the affected original blocks are included. Reject changed fields, duplicate IDs and unsupported values. Comparison --cache-only refuses a cache miss without sending a request.

python -m pytest -q test_pilot_integration.py passed 8 tests in 0.36s. Scripted full path exercised employment dates, skill grounding, JD extraction, cached replay, unchanged fit, semantic review and market staging. The original raw private response and live inference are still needed for field accuracy. Also observed 100 absent-fixture failures in the first clean export across three older test modules. The working tree with retained fixtures passed those tests. Next make fixture availability explicit and retest both environments.

## M7 · Reproducibility · checkpoint "test: preflight the full JD corpus and distinguish missing private fixtures"

M6 committed as d6653d524d3a479aa1e92039af60e41195a1d12b. Added benchmarks/preflight_jobs.py, conftest.py and requirements-dev-py312.lock (72 pinned distributions from the isolated venv). Updated test_job_intelligence_bounded_remediation.py and test_job_intelligence_persistence.py so absence of the whole private verification directory explicitly skips its dependent checks, including those importing load_case. A partially supplied directory still fails. Pytest uses inert values for legacy import settings. No production configuration changes.

python -m benchmarks.preflight_jobs submission/data/jobs.json verified 131 records, 124 distinct texts, 487 sections, 285 batches, 5,271 evidence blocks and 289 requests. Peak estimated input 2,406 tokens with the recovered schema. No model calls. python -m pytest -q with private fixtures passed 586 tests and 289 subtests in 9.70s. A fresh portable export passed 486 and 188 subtests with 100 explicit private-data skips in 5.17s. Python 3.12.16 used here. Office Python 3.10 not yet exercised. Next check the actual saved comparison reports and prepare a reproducible private replay.

## M8 · Whole-bullet experiment · checkpoint "feat: compare whole-bullet and fragment retrieval with stable citation IDs"

M7 committed as 91c5a9fde5cb98d28e821db480793ba35e0b29ae. Updated career_intelligence/{resume_retrieval,retrieval_context,semantic_review}.py, benchmarks/benchmark_resume_review.py and tests test_{retrieval_context,semantic_review}.py. No new dependencies. Default retrieval preserves December fragment rankings. Optional --passages bullets ranks unique expanded evidence once before lexical and vector fusion. Keep anchor snippets plus member IDs, evidence offsets and mode. Summarize accepted proposals separately from transport and protocol errors.

Checked saved CodeRound comparison text against the actual JD. All 39 pending items had matching retrieval queries, four shared the duration clause. Market preparation retained 6 literal skill mentions and withheld 14. These six are observations, subject to registry approval, not six canonical skills. python -m pytest -q test_retrieval_context.py test_benchmark_resume_review.py test_semantic_review.py passed 50 in 0.77s. Both synthetic benchmark modes matched 9 scripted outcomes. New embeddings, full private replay and accuracy comparisons remain office tasks. Next final release tests and handoff.

## Release · Documentation and handoff

M8 committed as e31f02ad1faa67cd2ca0f586e20a97530695e860. Added ASCEND_POST_SPRINT_CHECKPOINT.md, ASCEND_GPU_VALIDATION_GUIDE.md, ASCEND_NEXT_SESSION_CONTEXT.md and ASCEND_TEST_REPORT.md. Updated README.md and this log. No code or dependency change. Workspace checkpoint is the commit titled "docs: close Ascend cloud sprint with verified results and office handoff". The downloadable receipt records the closing SHA.

Final tests with retained data passed 589 tests and 289 subtests in 9.80s. The portable tree passed 489 tests and 188 subtests with 100 private skips in 5.18s. A fresh install from requirements-dev-py312.lock reproduced the same counts in 5.87s. pip check, compilation, both scripted benchmarks, all 131 JD preflights, PostgreSQL checks and Bash syntax checks passed. The immutable boundary file still matches its original checksum. Live model work remains unverified. Next run the private replay and inspect the complete bullet before any live requests.
