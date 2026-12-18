# Ascend | Autonomous development ledger

Branch `ascend/cloud-development-sprint`. Each entry is written with its milestone. A tree or commit ID in a subsequent entry identifies the preceding checkpoint. All inference during the sprint uses fixtures. Local shell commands use the isolated environment's Python.

## Boundary · 7a7972ee9a993b8ec8869f18b3a1f45af7ad3e49

Created ASCEND_PRE_SPRINT_CHECKPOINT.md after verifying 51 Git blobs, tree and commit against upstream ascend-v1. No runtime change. Pre-sprint SHA-256 f510876db588f7b275aff523bc3535208caa4ffaf8700dae03d1cd297fb6d81d. Next recover later pilot code.

## M0 · Recover December pilot · checkpoint "chore: recover December career intelligence pilot and offline tests"

- Added career_intelligence/{document_processing,source_index,extraction_planner,extraction_transport,extraction_engine,semantic_validation,degree_pathways,job_extraction_cache,resume_timeline,experience_fit,skill_fit,fit_score,capability_fit,pilot_feature_requirements,compare_resume_experience,extract_resume,resume_retrieval,response_protocol}.py. Recovered benchmarks/{benchmark_extraction_semantics,replay_healthcare_extraction}.py and root tests for document processing, indexing, planner, transport, engine, engine semantics and semantic validation. Recreated response_protocol.py and its seven tests from observed behavior. Adapted extract_resume.py to quarantine unsupported skills and flag incomplete extraction. Personal replay overrides remain private.
- Updated .gitignore, pytest.ini, requirements.txt and requirements-dev.txt. Pinned markdown-it-py 4.2.0, semchunk 4.1.1 and pytest 9.2.0. Kept legacy environments and data separate. The two ignored experiment directories contain duplicate tests.
- pip check passed. Initial collection needed legacy environment settings. With inert values and historical fixtures restored locally, python -m pytest -q passed 516 tests and 289 subtests in 10.55s. No live inference. Office differences still need reconciliation. Next repair wrapped evidence without changing rankings.
