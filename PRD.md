# Product Requirements Document: Incentahead Vision

## 1. Product Summary

Incentahead Vision is a local portfolio execution dashboard for INOV.AM and related PRR project work. It helps Incentahead users select a company and project, confirm source workbook locations, load execution data, inspect KPIs, compare approved versus executed values, and validate workbook-derived calculations against control sources.

The current product is a browser-based local dashboard served by `web_dashboard/local_dashboard_server.py`, with static UI files in `web_dashboard/` and generated dashboard data in `web_dashboard/dashboard-data.json`. The UI direction is now an analyst-console interface inspired by the Stitch optimization mockups: a focused workspace setup flow followed by a dashboard shell with persistent navigation, dense KPI cards, status-forward validation, and data-first tables.

## 2. Problem Statement

Project execution data is spread across multiple Excel workbooks, folder structures, payment request files, personnel hour maps, and execution control sheets. Manual inspection makes it difficult to quickly answer:

- Which companies and projects are available?
- Which source files are being used?
- How much eligible budget has been executed?
- Where are differences between Mapa, Execucao, Pessoal, and Movimentos sources?
- Which payment request or rubrica contributes to a discrepancy?

Incentahead Vision should reduce manual reconciliation effort by centralizing selection, import, visualization, and validation in one local workspace.

## 3. Goals

- Provide a clear workflow for choosing company, project, and source files before loading the dashboard.
- Show high-level project execution status through KPIs and charts.
- Support collaborator hour analysis by month, person, year, and work package.
- Compare approved versus executed values by WP and rubrica.
- Surface validation differences between source reports and rebuilt calculations.
- Present validation health and financial execution status using clear success, warning, and error states.
- Provide an analyst-console layout with persistent navigation for Project Health, Company Overview, Data Integrity, and Execution Map areas.
- Allow users to import additional Excel workbooks into the active dashboard without regenerating the full dataset manually.
- Keep the system runnable locally using existing workbook sources and generated JSON artifacts.

## 4. Non-Goals

- Replace the official Excel workbooks as the system of record.
- Provide cloud-hosted multi-user collaboration in the current phase.
- Write changes back into source workbooks.
- Implement authentication, permissions, or enterprise deployment controls.
- Guarantee access to OneDrive or external source paths when files are unavailable locally.

## 5. Target Users

- Project execution analysts who validate PRR/INOV.AM execution support.
- Incentahead consultants who need to review company-level and project-level status.
- Operations users who need a fast way to inspect source completeness before analysis.
- Data/platform maintainers responsible for extraction rules, validation logic, and future DuckDB integration.

## 6. Key User Workflows

### 6.1 Select And Load A Project

1. User opens the local dashboard at `http://127.0.0.1:8876/`.
2. User selects a company from the company grid.
3. User selects a project grouped by funding program.
4. User chooses or applies suggested source paths for:
   - Mapa file
   - Execucao file
   - Pessoal path
   - Movimentos path
5. User validates source paths.
6. User loads the dashboard for the selected dataset.

### 6.2 Inspect Execution Status

1. User reviews top-level project metadata and KPIs.
2. User checks KPI cards for eligible total, executed total, execution rate, and validation integrity.
3. User checks eligible versus executed values by WP.
4. User checks approved versus executed values by rubrica.
5. User filters payment request views where movement files are available.

### 6.3 Analyze Collaborator Time

1. User opens the collaborator hours panel.
2. User filters by person, WP, year, and month range.
3. User reviews summary totals and the people-month matrix.

### 6.4 Validate Source Consistency

1. User opens the validation control panel.
2. User compares calculated values against report/source values.
3. User identifies warning and error differences based on configured thresholds.
4. User reviews supporting tables for Execucao, Pessoal, Mapa, and Movimentos.

### 6.5 Import Another Workbook

1. User selects an Excel workbook from the dashboard header.
2. User clicks `Sync Workbook`.
3. Browser sends workbook bytes to the local Python parser API.
4. Parsed dataset is added to, or updates, the selectable company list.

## 7. Functional Requirements

### 7.1 Local Server

- The app must run locally through `py .\web_dashboard\local_dashboard_server.py`.
- The server must serve static dashboard assets from `web_dashboard/`.
- The server must expose `GET /api/health`.
- The server must expose `POST /api/import-workbook` for workbook imports.
- The server must reject unknown API routes with a structured JSON error.

### 7.2 Workspace Selection

- The UI must present available companies from the loaded dashboard payload.
- Projects must be grouped by program.
- Source setup must be required before loading a configured project.
- Suggested sources must be available when rules or generated data include known paths.
- Source validation must verify workbook sheet presence where browser access allows it.

### 7.3 Dashboard Rendering

- The dashboard must show project name, beneficiary, project code, source, and generation timestamp.
- The dashboard must use a persistent analyst-console shell with a dark sidebar and a project header.
- Sidebar navigation must include Project Health, Company Overview, Data Integrity, and Execution Map anchors.
- KPI cards must summarize eligible total, executed total, execution rate, and validation integrity.
- KPI cards must support visual status accents for success, warning, and error states.
- WP comparison must show executed versus eligible values.
- Rubrica comparison must show approved versus executed values, progress percentage, and over-execution highlighting.
- Movement/payment request segments must be visible where movement data exists.
- Empty states must be shown when a table or chart has no data.

### 7.4 Filters

- Collaborator analysis must support filtering by:
  - Person
  - WP
  - Year
  - From month
  - Until month
- Rubrica analysis must support filtering by payment request.
- Filters must reset when the active dataset changes.

### 7.5 Validation

- Validation views must compare calculated and reported values.
- Thresholds must support warning and error states.
- The default configured thresholds are:
  - Warning: `0.01`
  - Error: `0.02`
- Validation output must include totals and overall rows where possible.
- Validation should distinguish Execucao, Pessoal, Mapa, and Movimentos evidence.
- Validation must include summary health cards for Execucao, Pessoal, Mapa, and Movimentos.
- Validation health cards must surface the worst difference ratio and map it to matched, warning, or review states.

### 7.6 Workbook Import

- The dashboard must accept `.xlsx`, `.xlsm`, `.xlsb`, and `.xls` files.
- Imported workbooks must be parsed by the local Python API.
- If imported beneficiary already exists, the matching dataset should update.
- If imported beneficiary is new, it should be added to the selector/catalog.
- Import failures must show actionable messages, including whether the local Python bridge is missing.

### 7.7 Extraction And Rules

- Workbook parsing must be driven by `web_dashboard/workbook-rules.json`.
- Generated dashboard data must be written to `web_dashboard/dashboard-data.json`.
- Extraction must support project-specific overrides for investment, execution, hours, and movement rules.
- Source caching may be used to avoid direct reads from unstable source paths.

## 8. Data Requirements

Each dataset should provide enough structured data for:

- `project`: name, beneficiary, code, source path, generated timestamp, program where available.
- `time`: collaborator records, months, person, WP, and eligible/executed hour or money values.
- `investments`: approved or eligible values grouped by WP, rubrica, and tipologia.
- `movements`: payment request files, movement rows, rubrica mappings, and reference rows where available.
- `validation`: periods, matrix rows, totals, thresholds, and source comparison data.
- `validationSources`: source paths for Mapa, Execucao, Pessoal, and Movimentos where available.

## 9. UX Requirements

- First screen must be the operational workspace, not a marketing page.
- The workflow must make the required order obvious: company, project, source setup, dashboard.
- Workspace setup must use a focused card layout with a topbar and clear step progression.
- Dashboard view must feel like a professional execution control console, not a generic report page.
- Navigation must remain visible on desktop and collapse gracefully on narrower screens.
- KPI and validation cards must make the user's next review action obvious.
- Validation states must be readable and not hidden behind technical logs.
- Empty and error states must guide the user toward the next action.
- UI must remain usable inside VS Code Simple Browser or a standard local browser.
- Tables must remain horizontally scrollable when many months or periods are shown.
- Numeric financial and table values should use tabular/monospace styling where possible for easier comparison.

## 10. Visual Design Requirements

- Primary palette:
  - Deep navy shell: `#071426`
  - Primary action blue: `#075bc7`
  - Light app canvas: `#f6f8fb`
  - Card surface: `#ffffff`
  - Border gray: `#d8e1ec`
- Semantic colors:
  - Success: green for matched or healthy validation states.
  - Warning: amber for values above warning threshold.
  - Error: red for values above error threshold or over-execution.
- Shape language:
  - Controls and cards should use restrained 4-6px radius.
  - Large decorative rounding should be avoided.
- Layout:
  - Desktop dashboard uses a left sidebar plus right content area.
  - Dashboard content uses compact card and table modules.
  - Tables support horizontal overflow and sticky headers/first columns where already implemented.
- Typography:
  - Use system UI fonts for labels and body text.
  - Use tabular or monospace fonts for financial figures, percentages, and matrix values.

## 11. Technical Requirements

- Frontend must remain dependency-light and work as static browser assets.
- Stitch mockups may be used as visual inspiration, but the production app should not depend on Tailwind CDN, Google Fonts, remote images, or mockup-only code.
- Backend must remain runnable with local Python.
- Parsing logic should continue to use structured workbook APIs instead of manual string scraping where possible.
- Rule changes should be captured in JSON configuration rather than hard-coded per company when feasible.
- Data platform work should keep a path open for DuckDB-backed portfolio storage.

## 12. Success Metrics

- Time to load a configured project is under 10 seconds after server start for normal local data sizes.
- A user can identify missing source selections before entering the dashboard.
- A user can import a valid workbook and see it appear in the company/project workflow without restarting.
- Validation differences above configured thresholds are visually obvious.
- Analysts can answer eligible versus executed status by WP and rubrica without opening Excel.
- A user can understand whether validation is matched, warning, or error from the top validation cards before reading detailed tables.
- The refreshed UI remains usable at desktop and tablet widths without text overlap in major controls.

## 13. Risks And Open Questions

- Source paths may point to user-specific OneDrive or local folders that are unavailable on another machine.
- Browser folder access is limited and may vary by browser surface.
- Current data contains encoding artifacts in some labels; cleanup may be needed for production polish.
- Imported workbook parsing may not support every company-specific rule variation.
- Local-only execution limits collaboration and audit history.
- VS Code Simple Browser launch cannot always be controlled programmatically from the terminal.
- Mockup-inspired navigation anchors are currently visual/scroll anchors, not separate routed pages.
- Automated visual regression testing is not yet available in the local environment.

## 14. Roadmap

### Phase 1: Stabilize Local Dashboard

- Confirm the dashboard runs consistently on port `8876`.
- Improve setup instructions in `README.md`.
- Normalize visible encoding issues in UI text and generated data.
- Add smoke checks for server health and static page loading.

### Phase 2: Analyst Console UI

- Apply Stitch-inspired workspace setup and dashboard shell.
- Add persistent desktop sidebar and responsive navigation behavior.
- Upgrade KPI cards with status accents and validation integrity.
- Improve rubrica progress rows and over-execution highlighting.
- Add validation health cards above detailed reconciliation tables.

### Phase 3: Strengthen Validation

- Expand validation summaries for all configured companies.
- Add clearer discrepancy drill-downs by payment request, rubrica, WP, and source row.
- Add exportable validation reports.

### Phase 4: Improve Import Coverage

- Support more workbook layout variants through rules.
- Show parser warnings after import.
- Persist imported datasets across sessions where desired.

### Phase 5: Data Platform Integration

- Move portfolio datasets into DuckDB-backed storage.
- Add repeatable ingestion jobs.
- Track source file metadata, extraction runs, and validation history.

## 15. Acceptance Criteria

- Running `py .\web_dashboard\local_dashboard_server.py` starts the dashboard server.
- `GET http://127.0.0.1:8876/api/health` returns an OK response.
- Opening `http://127.0.0.1:8876/` displays the workspace selection flow.
- Selecting a configured company and project shows source setup fields.
- Validating valid sources enables the dashboard load action.
- Dashboard view renders the analyst-console shell with sidebar navigation and project header.
- Dashboard view renders KPIs, WP comparison, collaborator analysis, rubrica comparison, and validation sections.
- KPI cards include eligible total, executed total, execution rate, and validation integrity.
- Validation section includes health cards plus detailed reconciliation tables.
- Rubrica rows show progress and distinguish over-executed categories.
- Uploading a valid workbook through the UI either updates an existing company dataset or adds a new selectable company.
