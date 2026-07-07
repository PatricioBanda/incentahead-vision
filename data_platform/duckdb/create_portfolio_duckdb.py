import json
import re
import hashlib
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import duckdb


BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent.parent
DB_PATH = BASE_DIR / "incentahead_portfolio.duckdb"
SCHEMA_PATH = BASE_DIR / "schema.sql"
DASHBOARD_DATA_PATH = ROOT_DIR / "web_dashboard" / "dashboard-data.json"
RULES_PATH = ROOT_DIR / "web_dashboard" / "workbook-rules.json"


MONTH_ORDER = {
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "abr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "out": 10,
    "nov": 11,
    "dez": 12,
}


def slug(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_") or "item"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=OrderedDict)


def merge_dict(base, override):
    merged = OrderedDict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def parse_company_code(beneficiary: str) -> str | None:
    if not beneficiary:
        return None
    match = re.match(r"\s*(\d+)\s*-\s*", beneficiary)
    return match.group(1) if match else None


def month_parts(month_label: str) -> tuple[int, int]:
    year_text, month_text = month_label.split(" ", 1)
    return int(year_text), MONTH_ORDER[month_text.lower()]


def id_for(prefix: str, *parts: str) -> str:
    return f"{prefix}::" + "::".join(slug(part) for part in parts if part)


def execute_schema(con: duckdb.DuckDBPyConnection):
    con.execute(SCHEMA_PATH.read_text(encoding="utf-8"))


def clear_tables(con: duckdb.DuckDBPyConnection):
    deletes = [
        "DELETE FROM core.document_extractions",
        "DELETE FROM core.documents",
        "DELETE FROM core.hour_records",
        "DELETE FROM core.wp_financial_summaries",
        "DELETE FROM core.investment_rows",
        "DELETE FROM core.calendar_months",
        "DELETE FROM core.people",
        "DELETE FROM core.wps",
        "DELETE FROM core.workbook_rules",
        "DELETE FROM core.workbooks",
        "DELETE FROM core.project_companies",
        "DELETE FROM core.companies",
        "DELETE FROM core.portfolio_nodes",
        "DELETE FROM core.projects",
        "DELETE FROM core.project_types",
        "DELETE FROM core.programs",
        "DELETE FROM raw.dashboard_company_payloads",
        "DELETE FROM raw.workbook_rule_payloads",
        "DELETE FROM core.investment_exclusion_logs",
    ]
    for sql in deletes:
        con.execute(sql)


def insert_static_structure(con: duckdb.DuckDBPyConnection):
    con.execute(
        "INSERT INTO core.programs (program_id, program_code, program_name) VALUES (?, ?, ?)",
        ["program::prr", "PRR", "PRR"],
    )
    con.execute(
        "INSERT INTO core.project_types (project_type_id, program_id, type_code, type_name) VALUES (?, ?, ?, ?)",
        ["project_type::agendas_mobilizadoras", "program::prr", "agendas_mobilizadoras", "Agendas Mobilizadoras"],
    )
    con.execute(
        "INSERT INTO core.projects (project_id, program_id, project_type_id, project_code, project_name) VALUES (?, ?, ?, ?, ?)",
        ["project::inov_am", "program::prr", "project_type::agendas_mobilizadoras", "INOV.AM", "INOV.AM – Inovação em Fabricação Aditiva"],
    )
    node_rows = [
        ("node::program::prr", None, "program", "PRR", "PRR", "program::prr", None, None),
        (
            "node::project_type::agendas_mobilizadoras",
            "node::program::prr",
            "project_type",
            "agendas_mobilizadoras",
            "Agendas Mobilizadoras",
            "program::prr",
            None,
            None,
        ),
        (
            "node::project::inov_am",
            "node::project_type::agendas_mobilizadoras",
            "project",
            "INOV.AM",
            "INOV.AM – Inovação em Fabricação Aditiva",
            "program::prr",
            "project::inov_am",
            None,
        ),
    ]
    for row in node_rows:
        con.execute(
            """
            INSERT INTO core.portfolio_nodes
            (node_id, parent_node_id, node_type, node_code, node_name, program_id, project_id, company_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )


def load_to_duckdb():
    dashboard = load_json(DASHBOARD_DATA_PATH)
    rules = load_json(RULES_PATH)
    rules_by_key = {entry["key"]: entry for entry in rules["datasets"]}
    defaults = rules.get("defaults", {})
    loaded_at = datetime.now()

    con = duckdb.connect(str(DB_PATH))
    execute_schema(con)
    clear_tables(con)
    insert_static_structure(con)

    for company_key, payload in dashboard["datasets"].items():
        company_id = id_for("company", company_key)
        project_company_id = id_for("project_company", "inov_am", company_key)
        workbook_id = id_for("workbook", company_key, payload["project"]["source"])
        beneficiary = payload["project"]["beneficiary"]
        company_code = parse_company_code(beneficiary)

        con.execute(
            "INSERT INTO raw.dashboard_company_payloads (company_key, payload_json, loaded_at) VALUES (?, ?, ?)",
            [company_key, json.dumps(payload, ensure_ascii=False), loaded_at],
        )

        rule_payload = rules_by_key.get(company_key, {})
        con.execute(
            "INSERT INTO raw.workbook_rule_payloads (company_key, rule_json, loaded_at) VALUES (?, ?, ?)",
            [company_key, json.dumps(rule_payload, ensure_ascii=False), loaded_at],
        )

        con.execute(
            """
            INSERT INTO core.companies
            (company_id, company_key, company_code, company_name, source_beneficiary)
            VALUES (?, ?, ?, ?, ?)
            """,
            [company_id, company_key, company_code, beneficiary, beneficiary],
        )
        con.execute(
            """
            INSERT INTO core.project_companies
            (project_company_id, project_id, company_id, participation_role)
            VALUES (?, ?, ?, ?)
            """,
            [project_company_id, "project::inov_am", company_id, "beneficiary"],
        )
        con.execute(
            """
            INSERT INTO core.portfolio_nodes
            (node_id, parent_node_id, node_type, node_code, node_name, program_id, project_id, company_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                id_for("node", "company", company_key),
                "node::project::inov_am",
                "company",
                company_code or company_key,
                beneficiary,
                "program::prr",
                "project::inov_am",
                company_id,
            ],
        )
        con.execute(
            """
            INSERT INTO core.workbooks
            (workbook_id, project_company_id, source_filename, source_path, generated_at, import_origin)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                workbook_id,
                project_company_id,
                payload["project"]["source"],
                rule_payload.get("source"),
                payload["project"].get("generatedAt"),
                "dashboard_json",
            ],
        )

        merged_rule = merge_dict(defaults, rule_payload)
        investment_rule = merged_rule.get("investmentRules", {})
        hour_rule = merged_rule.get("hourRules", {})
        con.execute(
            """
            INSERT INTO core.workbook_rules
            (workbook_rule_id, workbook_id, eligible_mode, line_display_mode, investment_sheet_name, investment_header_row, investment_start_row,
             hour_sheet_prefix, person_detection_modes, raw_rule_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                id_for("workbook_rule", company_key),
                workbook_id,
                investment_rule.get("eligibleValue", {}).get("mode"),
                investment_rule.get("lineDisplayMode"),
                investment_rule.get("sheetName"),
                investment_rule.get("headerRow"),
                investment_rule.get("startRow"),
                hour_rule.get("sheetPrefix"),
                ",".join(hour_rule.get("personDetection", [])),
                json.dumps(rule_payload, ensure_ascii=False),
            ],
        )

        all_wp_codes = set()
        for row in payload["financial"].get("idtEligibleByWp", []):
            all_wp_codes.add(row["name"])
        for row in payload["financial"].get("rhEligibleByWp", []):
            all_wp_codes.add(row["name"])
        for row in payload["financial"].get("executedByWpFromHours", []):
            all_wp_codes.add(row["name"])
        for record in payload["time"].get("records", []):
            all_wp_codes.add(record["wp"])

        wp_ids = {}
        for wp_code in sorted(all_wp_codes):
            wp_id = id_for("wp", "inov_am", wp_code)
            wp_ids[wp_code] = wp_id
            con.execute(
                "INSERT INTO core.wps (wp_id, project_id, wp_code) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                [wp_id, "project::inov_am", wp_code],
            )

        month_ids = {}
        for month_label in payload["time"].get("months", []):
            year_num, month_num = month_parts(month_label)
            month_id = id_for("month", month_label)
            month_ids[month_label] = month_id
            con.execute(
                """
                INSERT INTO core.calendar_months (month_id, year_num, month_num, month_label)
                VALUES (?, ?, ?, ?)
                ON CONFLICT DO NOTHING
                """,
                [month_id, year_num, month_num, month_label],
            )

        people = sorted({record["person"] for record in payload["time"].get("records", [])})
        person_ids = {}
        for person_name in people:
            person_id = id_for("person", company_key, person_name)
            person_ids[person_name] = person_id
            con.execute(
                """
                INSERT INTO core.people (person_id, project_company_id, person_name)
                VALUES (?, ?, ?)
                """,
                [person_id, project_company_id, person_name],
            )

        idt_map = {row["name"]: row["value"] for row in payload["financial"].get("idtEligibleByWp", [])}
        rh_map = {row["name"]: row["value"] for row in payload["financial"].get("rhEligibleByWp", [])}
        executed_map = {row["name"]: row["value"] for row in payload["financial"].get("executedByWpFromHours", [])}
        for wp_code in sorted(all_wp_codes):
            con.execute(
                """
                INSERT INTO core.wp_financial_summaries
                (financial_summary_id, workbook_id, project_company_id, wp_id, idt_eligible_amount, rh_eligible_amount, executed_from_hours_amount)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    id_for("wp_financial", company_key, wp_code),
                    workbook_id,
                    project_company_id,
                    wp_ids[wp_code],
                    idt_map.get(wp_code, 0),
                    rh_map.get(wp_code, 0),
                    executed_map.get(wp_code, 0),
                ],
            )

        investment_rows = payload["financial"].get("investmentRows") or payload["financial"].get("idtInvestmentRows", [])
        for index, row in enumerate(investment_rows, start=1):
            wp_code = row.get("wp")
            wp_id = wp_ids.get(wp_code) if wp_code else None
            display_amount = row.get("eligible", 0)
            metadata = {
                "tipologia": row.get("tipologia"),
                "subtipo": row.get("subtipo"),
                "rubrica": row.get("rubrica"),
                "description": row.get("description"),
                "source": "dashboard_financial_investment_rows",
            }
            con.execute(
                """
                INSERT INTO core.investment_rows
                (investment_row_id, workbook_id, wp_id, tipologia, subtipo, rubrica, description,
                 chosen_eligible_amount, display_eligible_amount, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    id_for("investment_row", company_key, wp_code or "no_wp", str(index), row.get("rubrica") or "no_rubrica"),
                    workbook_id,
                    wp_id,
                    row.get("tipologia"),
                    row.get("subtipo"),
                    row.get("rubrica"),
                    row.get("description"),
                    display_amount,
                    display_amount,
                    json.dumps(metadata, ensure_ascii=False),
                ],
            )

        exclusion_log = payload.get("audit", {}).get("investmentExclusionLog", [])
        for entry in exclusion_log:
            con.execute(
                """
                INSERT INTO core.investment_exclusion_logs
                (exclusion_id, workbook_id, wp_code, reason, raw_row_data)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    id_for("exclusion", company_key, entry.get("reason", "unknown"), hashlib.md5(str(entry.get("row_data")).encode()).hexdigest()[:12]),
                    workbook_id,
                    entry.get("wp"),
                    entry.get("reason"),
                    json.dumps(entry.get("row_data"), ensure_ascii=False)
                ]
            )

        for record in payload["time"].get("records", []):
            con.execute(
                """
                INSERT INTO core.hour_records
                (hour_record_id, workbook_id, project_company_id, person_id, wp_id, month_id, month_index, hours_amount, executed_amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    id_for("hour_record", company_key, record["person"], record["wp"], record["month"]),
                    workbook_id,
                    project_company_id,
                    person_ids[record["person"]],
                    wp_ids[record["wp"]],
                    month_ids[record["month"]],
                    record.get("monthIndex"),
                    record.get("hours", 0),
                    record.get("eligibleExecuted", 0),
                ],
            )

    con.close()
    return DB_PATH


if __name__ == "__main__":
    db_path = load_to_duckdb()
    print(db_path)
