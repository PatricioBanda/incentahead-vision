# DuckDB Portfolio Database

This folder contains the first local analytics database for the incentive portfolio.

## What is here

- `schema.sql`
  DuckDB schemas, core tables, raw landing tables, and reporting views.
- `create_portfolio_duckdb.py`
  Creates and loads the DuckDB database from:
  - `web_dashboard/dashboard-data.json`
  - `web_dashboard/workbook-rules.json`
- `incentahead_portfolio.duckdb`
  The generated local database file after the loader runs.

## Model shape

The database is designed for multiple programs and multiple project families, not only `PRR > Agendas Mobilizadoras > INOV.AM`.

Main layers:

- `raw`
  Keeps JSON payload snapshots from the current dashboard extraction/rules.
- `core`
  Normalized entities and facts:
  - programs
  - project types
  - projects
  - companies
  - project companies
  - workbooks
  - workbook rules
  - investment rows
  - work packages
  - people
  - calendar months
  - WP financial summaries
  - hour records
  - documents
  - document extractions
- `mart`
  Denormalized analytical views for dashboards and reporting.

## Run

From the workspace root:

```powershell
& 'C:\Users\Lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' '.\data_platform\duckdb\create_portfolio_duckdb.py'
```

## Current scope

At the moment, the loader fills:

- portfolio structure for `PRR > Agendas Mobilizadoras > INOV.AM`
- one workbook per company
- workbook-rule metadata including `eligible_mode` and `line_display_mode`
- per-workbook investment rows from the dashboard extraction layer
- per-company WP eligible summaries
- per-person, per-WP, per-month hour and executed-value records

Right now, `core.investment_rows` stores the extracted dashboard investment lines, including the display-oriented eligible value used in the rubrica chart. A future step can still extend this to full raw workbook row capture with original and changed eligible columns side by side.

## Next logical extensions

1. Load raw `Faturas` rows into a new invoice fact table
2. Extend `core.investment_rows` with original workbook eligible/support-rate fields for full auditability
3. Add document ingestion metadata and extracted text
4. Build company/program/project comparison views
