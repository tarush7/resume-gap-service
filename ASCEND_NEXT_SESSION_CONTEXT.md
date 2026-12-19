# Ascend | Resume here

The project is **Ascend**. Work in [tarush7/resume-gap-service](https://github.com/tarush7/resume-gap-service/tree/ascend/cloud-development-sprint), branch `ascend/cloud-development-sprint`. The tested code checkpoint is e31f02ad1faa67cd2ca0f586e20a97530695e860. The closeout commit adds documentation only. The GitHub ascend-v1 baseline is 3c72739070b662b99a8102b72f0cdcf6e597b03e. The December office work was ahead of it. The restored source may differ from unpushed office edits. Preserve both trees. Do not merge or deploy without the owner's decision.

## Immediate action

Read ASCEND_GPU_VALIDATION_GUIDE.md and run steps 1–3. The first question is whether S005 on the private résumé expands to the complete S004/S005 bullet without leaking the next item. Use the saved December rankings first. Inspect the negative PRD authorship example too. Then test the live synthetic set, compare fragments and whole bullets and finally inspect one real Qwen decision. No network is needed for the saved replay. Do not re-extract the résumé just to replay the ranking.

## Architecture

```mermaid
flowchart TD
  A["n8n and job sources"] --> B["Nhost source jobs"]
  B --> C["Saved JD, planner and evidence IDs"]
  C --> D["Qwen extraction or cache replay"]
  D --> E["Python duration and evidence checks"]
  R["Versioned résumé"] --> F["Timeline and grounded skills"]
  E --> G["Existing fit and capability checks"]
  F --> G
  G --> H["Pending qualitative requirements"]
  R --> I["Résumé passages"]
  H --> J["Lexical and vector retrieval"]
  I --> J
  J --> K["Qwen proposals with scoped citations"]
  E --> L["Approved skills and job counts"]
  F --> L
```

The diagram shows intended data flow. The current pilot consumes local JSON exports. The market adapter reads comparison skill groups and optional résumé facts. No new live workflow connection has been deployed.

- JobDiscovery Service uses JobSpy for Indeed. LinkedIn and Naukri use Apify. Keep collection, Nhost, legacy FastAPI and the career_intelligence CLI separate.
- career_intelligence/document_processing.py, extraction_planner.py, source_index.py and extraction_transport.py prepare exact spans, compact request-local IDs and estimated budgets. extraction_engine.py performs grouped extraction, bounded recovery and semantic validation. job_extraction_cache.py replays complete matching replies. Cache-only mode refuses a miss.
- extract_resume.py supports bounded title recovery. A skipped skill makes skill coverage incomplete. resume_timeline.py counts completed employment months without overlap. The previous real pilot reported 22 months, two undated projects and nine unsupported skill citations. Recheck live. Preserve degree alternatives and ambiguous experience. A role title alone is insufficient for inferred tenure.
- compare_resume_experience.py retains the deterministic checks. fit_score.py uses weights 2 required, 1 preferred or unspecified. Assessed fit is met weight divided by assessed weight. Coverage is assessed weight divided by all weight. Open outcomes stay out of the assessed denominator. No partial credit, automatic tiering or score changes in this sprint.
- resume_retrieval.py uses nomic-embed-text:v1.5, lexical ranking and reciprocal rank fusion. retrieval_context.py verifies and expands spans. Fragment mode preserves the old layout. Bullet mode embeds each expanded span once. The private embedding cache stores model-specific vectors outside Git. The old 39-query report combines manual queries and CodeRound items.
- semantic_review.py reuses Ollama qwen3.5:9b on unresolved qualitative items. It produces a separate JSON report. Check status_counts for protocol failures, proposed_outcomes for model judgments and sources for evidence. An accepted citation still needs semantic checking. Quantified lines remain with Python. Never reduce review counts by inventing support.
- market_snapshot.py prepares grounded observations from complete local reports. sql/pilot/004_skill_market.sql introduces an isolated schema, approved aliases, unique job-skill pairs and filtered demand. It is opt-in and has only been applied to a disposable test instance. Count source jobs. Cross-platform merging remains deferred.

## Important evidence and priorities

The December manual endpoint was the saved vector pilot, before whole-bullet repair or live RAG decisions. CodeRound had 19 capability checks (11 review, 8 not evidenced), six open skill groups and no assessed fit. The four checks sharing a mixed duration clause must preserve the employer's alternatives. The Beep action was on a different fragment from the UX and requirements objects. Retrieval similarity alone cannot prove authorship.

Keep office inputs private under the old checkout. Expected files are benchmarks/real_resume.extracted.json, benchmarks/resume_retrieval_pilot.json, benchmarks/coderound_cache_check.json, benchmarks/real_resume.txt and submission/data/jobs.json. Start every experiment in a new private output folder. Never share raw résumé text, cache entries or secrets in Git.

Next collect human-labeled cases across multiple roles. Separate extraction misses, evidence retrieval misses and unsupported credit. Compare shortlisted support against both direct actions and near misses. Revisit patterns for mixed experience clauses, skills with weak grounding and evidence splitting using validation results. Only then decide on scoring, persistent integration, aliases and dashboard changes. Keep changes legible for interviews with a small visual and a before/after example. The ledger records the boundary and every milestone. ASCEND_TEST_REPORT.md distinguishes saved inputs, simulated inference and pending live checks.
