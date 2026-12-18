# Ascend | Pre-sprint checkpoint

Recorded **2026-12-19T00:39:27+05:30** (India). This is the immutable boundary before implementation.

## Verified upstream

- https://github.com/tarush7/resume-gap-service.git (public), branch `ascend-v1`, commit `3c72739070b662b99a8102b72f0cdcf6e597b03e`, tree `95a68d5951913b45f5f7b83137405ffaaf02c89d`. Latest commit adds the evidence-backed contracts. Branches seen at inspection were ascend-v1 and main. The requested sprint branch did not exist.
- History through `1a1d239` (development baseline), `31dbe67` (main), `4d950d3` and `70468c9`. The GitHub API supplied metadata and missing blobs. All 51 upstream blobs including those sourced from the prior audit archive, the full tree and the shallow commit were verified by Git object hash. Direct git transport failed TLS verification.
- Upstream includes the legacy FastAPI service, job_intelligence, SQL migrations, offline tests and career_intelligence contracts. Requirements pin FastAPI, Pydantic, Uvicorn, LangExtract, httpx and dotenv. The README's 427-test count predates contracts. The office recorded 441 tests with contracts. Some legacy tests require ignored fixtures.

## Later manual state

December development is absent from both inspected branches. The office working tree and its local commits are inaccessible. Recover the available December modules and prior tests as a distinct import. Use saved workspace sources, delivered cache and retrieval files and archived component tests. The response parser in the verification copy is a test stand-in. The office accepted a single JSON fence and skipped unsupported résumé skills. The available extract_resume copy raises on a bad skill. These differences require explicit reconciliation. The original office files and complete local benchmark folder cannot be certified byte-identical. Keep personal documents, extracted outputs, local replay corrections, snapshots and credentials out of the public branch.

- Service boundary: n8n orchestrates LinkedIn and Naukri via Apify and Indeed via the separate JobDiscovery Service. Nhost stores source jobs. This repository owns extraction and evaluation. The career pilot operates on saved inputs. Legacy /analysis/compare is a separate path.
- Recorded milestones: 131 JDs reconstructed, 289 prepared requests after compact serialization. Tests covered evidence offsets, bounded extraction recovery, duration and role alternatives, degree pathways, overlap removal, skill checks and capability matching. Real résumé extraction required an assisted replay. No general extraction accuracy measurement. The dated employment pilot counted 22 completed months. Two projects lacked dates. Nine skill claims lost their grounding.
- The live JD cache replay took 0.191 seconds and matched the first report. CodeRound had four review and two unknown score groups. Capability results were eleven review and eight not_evidenced, outside scoring. Ten reviews involved unsupported verbs. Weighted scoring changes, partial credit and automated ranking are deferred.
- Last confirmed manual step on 18 December: nomic-embed-text:v1.5 produced a report for 28 blocks, 39 unique queries, top five. Both Beep queries ranked S005 first. S004 contains the action and S005 continues it. Similar pairs include S019/S020 and S025/S026. A PRD query retrieved a related product bullet without evidence of PRD authorship. No live RAG evaluation was performed. Retrieval ranks alone cannot validate a claim.

## Next work in order

1. After restoring the available December baseline, first fix résumé evidence continuity. Recover the rest of the same wrapped bullet from the original text, retain citations and avoid crossing bullets, headings or sections. Recheck positive and negative cases.
2. Prepare grounded semantic review of unresolved claims via existing Qwen/Ollama, local validation, evidence IDs and bounded failure handling. Keep experience arithmetic in Python and preserve current fit policy.
3. Test multiple jobs, compare keyword, vector and hybrid retrieval, and measure unsupported credit and unresolved results. Calibrate with a held-out set and live inference. Reuse résumé vectors per version where practical.
4. Prepare downstream integration of validated facts, approved aliases and distinct job-skill counts once the upstream path is testable. Defer live writes, automatic tier decisions, JD monitoring and cross-platform vacancy merges. Preserve exact source spans. Avoid per-employer rules, blind similarity thresholds and repeated full-document inference.

Autonomous work belongs on `ascend/cloud-development-sprint`. The ledger records each subsequent milestone and any deviations.
