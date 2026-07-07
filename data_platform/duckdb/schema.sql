CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS mart;

CREATE TABLE IF NOT EXISTS raw.dashboard_company_payloads (
  company_key VARCHAR PRIMARY KEY,
  payload_json JSON NOT NULL,
  loaded_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.workbook_rule_payloads (
  company_key VARCHAR PRIMARY KEY,
  rule_json JSON NOT NULL,
  loaded_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS core.programs (
  program_id VARCHAR PRIMARY KEY,
  program_code VARCHAR NOT NULL UNIQUE,
  program_name VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.project_types (
  project_type_id VARCHAR PRIMARY KEY,
  program_id VARCHAR NOT NULL REFERENCES core.programs(program_id),
  type_code VARCHAR NOT NULL,
  type_name VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (program_id, type_code)
);

CREATE TABLE IF NOT EXISTS core.projects (
  project_id VARCHAR PRIMARY KEY,
  program_id VARCHAR NOT NULL REFERENCES core.programs(program_id),
  project_type_id VARCHAR NOT NULL REFERENCES core.project_types(project_type_id),
  project_code VARCHAR,
  project_name VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.portfolio_nodes (
  node_id VARCHAR PRIMARY KEY,
  parent_node_id VARCHAR,
  node_type VARCHAR NOT NULL,
  node_code VARCHAR,
  node_name VARCHAR NOT NULL,
  program_id VARCHAR REFERENCES core.programs(program_id),
  project_id VARCHAR REFERENCES core.projects(project_id),
  company_id VARCHAR,
  metadata_json JSON
);

CREATE TABLE IF NOT EXISTS core.companies (
  company_id VARCHAR PRIMARY KEY,
  company_key VARCHAR NOT NULL UNIQUE,
  company_code VARCHAR,
  company_name VARCHAR NOT NULL,
  source_beneficiary VARCHAR,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.project_companies (
  project_company_id VARCHAR PRIMARY KEY,
  project_id VARCHAR NOT NULL REFERENCES core.projects(project_id),
  company_id VARCHAR NOT NULL REFERENCES core.companies(company_id),
  participation_role VARCHAR DEFAULT 'beneficiary',
  active_flag BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (project_id, company_id)
);

CREATE TABLE IF NOT EXISTS core.workbooks (
  workbook_id VARCHAR PRIMARY KEY,
  project_company_id VARCHAR NOT NULL REFERENCES core.project_companies(project_company_id),
  source_filename VARCHAR NOT NULL,
  source_path VARCHAR,
  generated_at TIMESTAMP,
  import_origin VARCHAR NOT NULL DEFAULT 'dashboard_json',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.workbook_rules (
  workbook_rule_id VARCHAR PRIMARY KEY,
  workbook_id VARCHAR NOT NULL REFERENCES core.workbooks(workbook_id),
  eligible_mode VARCHAR,
  line_display_mode VARCHAR,
  investment_sheet_name VARCHAR,
  investment_header_row INTEGER,
  investment_start_row INTEGER,
  hour_sheet_prefix VARCHAR,
  person_detection_modes VARCHAR,
  raw_rule_json JSON,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE core.workbook_rules ADD COLUMN IF NOT EXISTS line_display_mode VARCHAR;

CREATE TABLE IF NOT EXISTS core.wps (
  wp_id VARCHAR PRIMARY KEY,
  project_id VARCHAR NOT NULL REFERENCES core.projects(project_id),
  wp_code VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (project_id, wp_code)
);

CREATE TABLE IF NOT EXISTS core.people (
  person_id VARCHAR PRIMARY KEY,
  project_company_id VARCHAR NOT NULL REFERENCES core.project_companies(project_company_id),
  person_name VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (project_company_id, person_name)
);

CREATE TABLE IF NOT EXISTS core.calendar_months (
  month_id VARCHAR PRIMARY KEY,
  year_num INTEGER NOT NULL,
  month_num INTEGER NOT NULL,
  month_label VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (year_num, month_num)
);

CREATE TABLE IF NOT EXISTS core.investment_rows (
  investment_row_id VARCHAR PRIMARY KEY,
  workbook_id VARCHAR NOT NULL REFERENCES core.workbooks(workbook_id),
  wp_id VARCHAR REFERENCES core.wps(wp_id),
  tipologia VARCHAR,
  subtipo VARCHAR,
  rubrica VARCHAR,
  description VARCHAR,
  original_eligible_amount DOUBLE,
  changed_eligible_amount DOUBLE,
  chosen_eligible_amount DOUBLE,
  display_eligible_amount DOUBLE,
  support_rate DOUBLE,
  final_incentive_amount DOUBLE,
  metadata_json JSON,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE core.investment_rows ADD COLUMN IF NOT EXISTS display_eligible_amount DOUBLE;

CREATE TABLE IF NOT EXISTS core.wp_financial_summaries (
  financial_summary_id VARCHAR PRIMARY KEY,
  workbook_id VARCHAR NOT NULL REFERENCES core.workbooks(workbook_id),
  project_company_id VARCHAR NOT NULL REFERENCES core.project_companies(project_company_id),
  wp_id VARCHAR NOT NULL REFERENCES core.wps(wp_id),
  idt_eligible_amount DOUBLE NOT NULL DEFAULT 0,
  rh_eligible_amount DOUBLE NOT NULL DEFAULT 0,
  executed_from_hours_amount DOUBLE NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (workbook_id, wp_id)
);

CREATE TABLE IF NOT EXISTS core.hour_records (
  hour_record_id VARCHAR PRIMARY KEY,
  workbook_id VARCHAR NOT NULL REFERENCES core.workbooks(workbook_id),
  project_company_id VARCHAR NOT NULL REFERENCES core.project_companies(project_company_id),
  person_id VARCHAR NOT NULL REFERENCES core.people(person_id),
  wp_id VARCHAR NOT NULL REFERENCES core.wps(wp_id),
  month_id VARCHAR NOT NULL REFERENCES core.calendar_months(month_id),
  month_index INTEGER,
  hours_amount DOUBLE NOT NULL DEFAULT 0,
  executed_amount DOUBLE NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (workbook_id, person_id, wp_id, month_id)
);

CREATE TABLE IF NOT EXISTS core.documents (
  document_id VARCHAR PRIMARY KEY,
  program_id VARCHAR REFERENCES core.programs(program_id),
  project_id VARCHAR REFERENCES core.projects(project_id),
  company_id VARCHAR REFERENCES core.companies(company_id),
  workbook_id VARCHAR REFERENCES core.workbooks(workbook_id),
  document_name VARCHAR NOT NULL,
  document_type VARCHAR,
  storage_path VARCHAR,
  source_system VARCHAR,
  checksum_sha256 VARCHAR,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.document_extractions (
  extraction_id VARCHAR PRIMARY KEY,
  document_id VARCHAR NOT NULL REFERENCES core.documents(document_id),
  extraction_type VARCHAR NOT NULL,
  extracted_text VARCHAR,
  extracted_json JSON,
  model_name VARCHAR,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS core.investment_exclusion_logs (
  exclusion_id VARCHAR PRIMARY KEY,
  workbook_id VARCHAR NOT NULL REFERENCES core.workbooks(workbook_id),
  wp_code VARCHAR,
  reason VARCHAR NOT NULL,
  raw_row_data JSON,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE VIEW mart.vw_company_kpis AS
SELECT
  pc.project_company_id,
  c.company_key,
  c.company_name,
  p.project_name,
  COALESCE(SUM(wfs.idt_eligible_amount), 0) AS total_idt_eligible,
  COALESCE(SUM(wfs.rh_eligible_amount), 0) AS total_rh_eligible,
  COALESCE(SUM(hr.executed_amount), 0) AS total_executed,
  COALESCE(SUM(hr.hours_amount), 0) AS total_hours,
  CASE
    WHEN COALESCE(SUM(wfs.idt_eligible_amount), 0) = 0 THEN 0
    ELSE COALESCE(SUM(hr.executed_amount), 0) / SUM(wfs.idt_eligible_amount)
  END AS execution_rate
FROM core.project_companies pc
JOIN core.companies c ON c.company_id = pc.company_id
JOIN core.projects p ON p.project_id = pc.project_id
LEFT JOIN core.wp_financial_summaries wfs ON wfs.project_company_id = pc.project_company_id
LEFT JOIN core.hour_records hr ON hr.project_company_id = pc.project_company_id
GROUP BY 1, 2, 3, 4;

CREATE OR REPLACE VIEW mart.vw_company_wp_execution AS
SELECT
  pc.project_company_id,
  c.company_key,
  c.company_name,
  w.wp_code,
  COALESCE(SUM(wfs.idt_eligible_amount), 0) AS idt_eligible_amount,
  COALESCE(SUM(wfs.rh_eligible_amount), 0) AS rh_eligible_amount,
  COALESCE(SUM(hr.executed_amount), 0) AS executed_amount,
  CASE
    WHEN COALESCE(SUM(wfs.idt_eligible_amount), 0) = 0 THEN 0
    ELSE COALESCE(SUM(hr.executed_amount), 0) / SUM(wfs.idt_eligible_amount)
  END AS execution_rate
FROM core.project_companies pc
JOIN core.companies c ON c.company_id = pc.company_id
JOIN core.wps w ON w.project_id = pc.project_id
LEFT JOIN core.wp_financial_summaries wfs
  ON wfs.project_company_id = pc.project_company_id
 AND wfs.wp_id = w.wp_id
LEFT JOIN core.hour_records hr
  ON hr.project_company_id = pc.project_company_id
 AND hr.wp_id = w.wp_id
GROUP BY 1, 2, 3, 4;

CREATE OR REPLACE VIEW mart.vw_person_month_hours AS
SELECT
  c.company_key,
  c.company_name,
  p.person_name,
  w.wp_code,
  cm.month_label,
  cm.year_num,
  cm.month_num,
  hr.hours_amount,
  hr.executed_amount
FROM core.hour_records hr
JOIN core.people p ON p.person_id = hr.person_id
JOIN core.project_companies pc ON pc.project_company_id = hr.project_company_id
JOIN core.companies c ON c.company_id = pc.company_id
JOIN core.wps w ON w.wp_id = hr.wp_id
JOIN core.calendar_months cm ON cm.month_id = hr.month_id;

CREATE OR REPLACE VIEW mart.vw_company_rubrica_eligible AS
SELECT
  c.company_key,
  c.company_name,
  w.wp_code,
  ir.tipologia,
  ir.rubrica,
  COALESCE(SUM(ir.display_eligible_amount), 0) AS eligible_display_amount,
  COALESCE(SUM(ir.chosen_eligible_amount), 0) AS eligible_analytic_amount
FROM core.investment_rows ir
JOIN core.workbooks wb ON wb.workbook_id = ir.workbook_id
JOIN core.project_companies pc ON pc.project_company_id = wb.project_company_id
JOIN core.companies c ON c.company_id = pc.company_id
LEFT JOIN core.wps w ON w.wp_id = ir.wp_id
GROUP BY 1, 2, 3, 4, 5;
