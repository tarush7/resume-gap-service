# Ascend frontend

Ascend runs as a Vite single-page application with React, TypeScript, React Router and Apache ECharts. The approved offline prototype remains in [reference/approved.html](reference/approved.html). [CODEX-HANDOFF.md](CODEX-HANDOFF.md) describes the original baseline and demo acceptance checks. Use the commands below for the converted app.

## Local development

Use Node 22.12 or newer and npm. From the project root run

```sh
npm ci
npm run dev
```

Open the local URL printed by Vite. Changes reload automatically. On Windows, use `npm.cmd` if PowerShell blocks `npm.ps1`. No account, API keys, backend or external font service is required.

Choose **Sample data → Reset sample workspace** for the original 14-day view. The sample ends on 18 December 2026. Its 143 discoveries include 57 strong fits and 17 shortlisted jobs. Review decisions persist in local storage for the current origin when available. Without storage they last until reload. Changing the comparison resume updates evidence and prompt text. Scores stay tied to the original evaluation resume.

## Build and verify

| Command | Purpose |
| --- | --- |
| `npm run typecheck` | Check the app, tests and configuration with strict TypeScript. |
| `npm run build` | Type check and emit the production app and third-party notices in `dist/`. |
| `npm run preview` | Serve an existing production build locally. |
| `npm run test:unit` | Check selectors, query parsing, data validation, date windows and prompt contents without a browser. |
| `npm test` | Run the complete suite on the local development server, starting it if needed. |
| `npm run test:e2e` | Run only the browser and visual tests. |
| `npm run test:preview` | Rebuild and run the full suite against a temporary production preview. |

Playwright uses installed Chrome at its standard Windows location when present. Otherwise run `npx playwright install chromium` once. Set `ASCEND_BROWSER` to choose an installed Playwright browser channel, or `ASCEND_BASE_URL` to run against an existing local server.

Visual tests load the approved HTML and the running application in the same browser at 1440 × 1080 and 390 × 844. Full-page captures for all four views and a phone drawer capture are in `test-results/` after a run. The comparison allows fewer than 0.2% changed pixels after excluding small channel differences. Interaction tests exercise real canvas positions, browser history, review persistence, prompt copy and download, and loading and recovery.

Serve `dist/` through HTTP. For production hosting, configure the static host to serve `index.html` for application routes and serve the files under `/assets/` directly.

## Project map

| Location | Responsibility |
| --- | --- |
| `index.html`, `src/main.tsx` | Browser entry point, router and provider selection |
| `src/app/` | Loading and retry, shared workspace, navigation and URL updates |
| `src/pages/` | Overview at `/`, Jobs at `/jobs`, Skill demand at `/skill-demand` and Resume gaps at `/resume-gaps` |
| `src/components/` | Header, filters, controls, job rows and drawer, skill details and export dialog |
| `src/charts/` | Shared lazy ECharts canvas, resize and disposal, tooltips and click handling |
| `src/domain/` | Validated model, filters, ranking, activity, coverage and prompt generation |
| `src/data/` | Provider contract, sample adapter and fixed snapshot of the original 243 jobs |
| `style.css` | Approved responsive styles and local Inter and Manrope fonts |
| `tests/` | Domain checks and Playwright browser tests |

The URL records the shared filters and view selections. In a fresh 14-day workspace, [11 December](http://127.0.0.1:5173/jobs?date=2026-12-11) has 15 records and [Docker](http://127.0.0.1:5173/jobs?skill=docker) has 56. The drawer uses the `job` parameter. Opening it from the list adds a history entry so Back closes it. The sample adapter stores review decisions separately from the job evaluations.

## Future Nhost and Hasura integration

Implement [WorkspaceProvider](src/data/provider.ts) and inject it in [src/main.tsx](src/main.tsx) after confirming the schema, user authorization and service contracts. The current milestone includes only the sample provider.

- Map an authenticated read to the [workspace schema](src/domain/model.ts) and reviews. Respect the abort signal. Supply stable source job IDs, normalized skill IDs, ISO discovery dates, stored scores and tiers, and evidence for each resume.
- Return the complete population for the supported window. The selectors and exported counts assume a complete snapshot. If the service paginates, fetch all pages or replace the local aggregations with verified counts from the same filtered population.
- Send decisions through the confirmed authorized write path. A null decision returns a job to review. Return the updated review map and omit `resetSample` in the live provider.
- Keep administrative credentials on the server. The sample provider uses the original storage key only for fictional data.
