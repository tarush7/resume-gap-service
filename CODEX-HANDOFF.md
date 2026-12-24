# Ascend | Frontend handoff

Use this folder as the starting point for the Ascend frontend. Open `reference/approved.html` locally to see the interactive design. It works offline with a fixed set of fictional jobs, two sample resumes and illustrative scores. The source is editable React with Apache ECharts, Lucide icons, Inter and Manrope.

## Run the baseline

Use Node.js with npm. The baseline was tested with Node 24. From the extracted directory run the following commands.

```sh
npm ci
npm run build
```

Open `dist/index.html` in a browser. Rebuild after editing. Keep the reference file available for visual comparison.

## First task for Codex on the home PC

Build and inspect the baseline first. Refactor the supplied React source into a maintainable frontend. Preserve the reference layout, typography, spacing, colors, responsive behavior, chart tooltips and interactions. Use the existing build if sufficient. Add a local development command with automatic updates. Keep the work confined to the frontend and verify it with the included sample data.

- Start in `wireframe.jsx`. Extract the four views and shared controls. Keep the selected role, location, source and discovery window consistent across views. Keep review decisions separate from the fit score.
- Keep the Apache ECharts interactions in `charts.jsx`, including cleanup on view change, responsive resizing, click-through from job activity and filtering from the coverage ring.
- Keep the styles in `style.css`. Compare the result with the reference at desktop and phone widths. Keep the chart labels readable and the job detail drawer usable.
- Isolate the fixtures from `data.js` behind a replaceable data provider. Retain a clearly labeled demo mode with local shortlist and pass decisions. Provide loading, empty and retry states. Use the existing counts and sample scores to check parity.
- Run the build, exercise each flow below, and report verified results, changed files and startup commands. Stop after this frontend milestone.

## Acceptance checks

Use Sample data > Reset sample workspace first. The following counts belong to the demo with the last 14 days selected.

| Action | Expected result |
| --- | --- |
| Open Overview | 143 discoveries, 57 strong fits and 17 shortlisted jobs |
| Select the discovery line on 11 December | Jobs opens with the date filter and 15 matching records |
| Bookmark the Orbit Labs AI Engineer job | Shortlist increases to 18 and survives reload where browser storage is available |
| Select Docker in Skill demand | 56 of 143 jobs, with a link to those same 56 records |
| Select No evidence on the coverage ring | Resume gaps shows Docker, AWS and CI/CD for the AI engineering resume |
| Filter to Pune | Overview and Skill demand both use 34 jobs |
| Export prompt | Text uses the selected resume and the counts for the filtered job set |

## Later integration

Confirm the Nhost/Hasura schema and existing service contracts before connecting live data. Read stored evaluations for fit scores and tiers. Count each source job once per normalized skill. Use verified counts for prompt export. Confirm the authorized write path for review decisions. Keep administrative credentials on the server. The sample score thresholds, date anchor and role examples are design fixtures.
