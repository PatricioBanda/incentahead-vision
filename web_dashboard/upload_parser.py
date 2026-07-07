from __future__ import annotations

from datetime import datetime
from io import BytesIO
import unicodedata

import openpyxl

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


def clean_number(value):
    if value in (None, ""):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return 0.0


def normalize_text(value):
    text = " ".join(str(value or "").strip().split())
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text


def get_header_map(header_row):
    return {normalize_text(value).lower(): idx for idx, value in enumerate(header_row)}


def find_column_index(header_map, aliases):
    alias_keys = [normalize_text(alias).lower() for alias in aliases]
    for key, idx in header_map.items():
        if any(alias in key for alias in alias_keys):
            return idx
    return -1


def eligible_from_mode(original, changed, mode):
    if mode == "changed_only":
        return changed
    if mode == "original_only":
        return original
    return changed if changed else original


def collaborator_name(value):
    text = normalize_text(value)
    if not text.startswith("AG") or " - " not in text:
        return None
    _, name = text.split(" - ", 1)
    return name.strip() or None


def month_label(year, month):
    if year is None or month is None:
        return None
    month_text = str(month).strip().lower()
    if not month_text or month_text not in MONTH_ORDER:
        return None
    return f"{int(year)} {month_text}"


def month_sort_key(value):
    year, month = value.split(" ", 1)
    return int(year), MONTH_ORDER.get(month.lower(), 99)


def beneficiary_from_capa(ws):
    for row in range(13, 90):
      if normalize_text(ws[f"A{row}"].value).lower() == "x":
          return normalize_text(ws[f"B{row}"].value)
    return ""


def round_rows(items):
    return [{"name": str(name), "value": round(value, 2)} for name, value in items if name is not None and value]


def parse_uploaded_workbook_bytes(raw_bytes, file_name, eligible_mode="prefer_changed_else_original"):
    wb = openpyxl.load_workbook(BytesIO(raw_bytes), data_only=True)
    if "Investimentos" not in wb.sheetnames or "Capa" not in wb.sheetnames:
        raise ValueError("Workbook needs at least 'Investimentos' and 'Capa' sheets.")

    invest_ws = wb["Investimentos"]
    capa_ws = wb["Capa"]
    invest_rows = list(invest_ws.iter_rows(values_only=True))

    header_row_index = next(
        (idx for idx, row in enumerate(invest_rows) if any("wp" in normalize_text(cell).lower() for cell in row if cell is not None)),
        -1,
    )
    if header_row_index < 0:
        raise ValueError("Could not detect investment header row.")

    header_map = get_header_map(invest_rows[header_row_index] or [])
    col_idx = {
        "wp": find_column_index(header_map, ["WP", "Atividade", "Work Package"]),
        "tipo": find_column_index(header_map, ["Tipologia", "Tipo"]),
        "orig": find_column_index(header_map, ["Investimento Elegivel", "Elegivel Original", "Valor Elegivel", "Dotacao", "Investimento Aprovado"]),
        "rev": find_column_index(header_map, ["Elegivel Revisto", "Valor Alterado", "Elegivel Alterado", "Investimento Elegivel Revisto"]),
    }

    idt_eligible_by_wp = {}
    for row in invest_rows[header_row_index + 1 :]:
        wp = normalize_text(row[col_idx["wp"]]) if col_idx["wp"] != -1 and col_idx["wp"] < len(row) else ""
        tipologia = normalize_text(row[col_idx["tipo"]]) if col_idx["tipo"] != -1 and col_idx["tipo"] < len(row) else ""
        original_eligible = clean_number(row[col_idx["orig"]]) if col_idx["orig"] != -1 and col_idx["orig"] < len(row) else 0
        changed_eligible = clean_number(row[col_idx["rev"]]) if col_idx["rev"] != -1 and col_idx["rev"] < len(row) else 0
        eligible = eligible_from_mode(original_eligible, changed_eligible, eligible_mode)
        if wp and tipologia == "IDT" and eligible:
            idt_eligible_by_wp[wp] = idt_eligible_by_wp.get(wp, 0) + eligible

    blocked = {
        "WP 1",
        "WP 9",
        "WP 10",
        "WP 11",
        "WP 14",
        "WP 16",
        "WP 17",
        "WP 18",
        "WP 19",
        "WP 20",
        "WP 21",
        "WP 22",
        "Total",
        "Taxa imputação",
        "Taxa SS",
        "Salário base",
        "Valor Elegível",
        "Horas trabalháveis",
        "Faltas",
        "Ano",
    }

    project_months = set()
    person_month_wp_money = {}
    person_wp_money = {}
    people_money = {}
    person_month_wp_hours = {}
    people_hours = {}

    for sheet_name in wb.sheetnames:
        if not sheet_name.startswith("Mapa de horas_WP"):
            continue
        wp = normalize_text(sheet_name.replace("Mapa de horas_", ""))
        rows = list(wb[sheet_name].iter_rows(values_only=True))
        current_person = None
        current_years = []
        current_months = []
        value_start_col = 2

        for row_index, row in enumerate(rows):
            row = row or []
            label = normalize_text(row[1] if len(row) > 1 else "")
            next_label = normalize_text(rows[row_index + 1][1] if row_index + 1 < len(rows) and len(rows[row_index + 1]) > 1 else "")

            if row_index < 10:
                for idx, cell in enumerate(row):
                    if "jan" in str(cell or "").lower():
                        value_start_col = idx
                        break

            person = collaborator_name(label)
            if not person and label and next_label == "Ano":
                raw = label.strip()
                if raw and raw not in blocked and not raw.startswith("Atividade"):
                    person = raw

            if person:
                current_person = person
                current_years = []
                current_months = []
                continue

            if label == "Ano":
                current_years = []
                active_year = None
                for value in row[value_start_col:]:
                    if isinstance(value, (int, float)):
                        active_year = int(value)
                    current_years.append(active_year)
                continue

            if "calend" in label.lower():
                current_months = list(row[value_start_col:])
                continue

            if "valor eleg" in label.lower() and current_person:
                for idx, value in enumerate(row[value_start_col:]):
                    amount = clean_number(value)
                    period = month_label(current_years[idx] if idx < len(current_years) else None, current_months[idx] if idx < len(current_months) else None)
                    if not amount or not period:
                        continue
                    project_months.add(period)
                    cell_key = (current_person, wp, period)
                    wp_key = (current_person, wp)
                    person_month_wp_money[cell_key] = person_month_wp_money.get(cell_key, 0) + amount
                    people_money[current_person] = people_money.get(current_person, 0) + amount
                    person_wp_money[wp_key] = person_wp_money.get(wp_key, 0) + amount
                continue

            if label.lower().startswith("atividade") and current_person:
                for idx, value in enumerate(row[value_start_col:]):
                    hours = clean_number(value)
                    period = month_label(current_years[idx] if idx < len(current_years) else None, current_months[idx] if idx < len(current_months) else None)
                    if not hours or not period:
                        continue
                    project_months.add(period)
                    cell_key = (current_person, wp, period)
                    person_month_wp_hours[cell_key] = person_month_wp_hours.get(cell_key, 0) + hours
                    people_hours[current_person] = people_hours.get(current_person, 0) + hours

    months = sorted(project_months, key=month_sort_key)
    month_index_map = {month: idx for idx, month in enumerate(months)}
    records = []
    for (person, wp, month), hours in person_month_wp_hours.items():
        records.append(
            {
                "person": person,
                "wp": wp,
                "month": month,
                "monthIndex": month_index_map.get(month, 0),
                "hours": round(hours, 2),
                "eligibleExecuted": round(person_month_wp_money.get((person, wp, month), 0), 2),
            }
        )

    executed_by_wp = {}
    for (_, wp), value in person_wp_money.items():
        executed_by_wp[wp] = executed_by_wp.get(wp, 0) + value

    project_name = normalize_text(capa_ws["C6"].value or "Uploaded project")
    project_code = normalize_text(capa_ws["C7"].value or "")
    beneficiary = beneficiary_from_capa(capa_ws) or file_name.rsplit(".", 1)[0]

    eligible_total = round(sum(idt_eligible_by_wp.values()), 2)
    executed_total = round(sum(people_money.values()), 2)
    hours_total = round(sum(people_hours.values()), 2)
    upload_key = f"upload_{int(datetime.now().timestamp() * 1000)}"

    return {
        "key": upload_key,
        "project": {
            "name": project_name,
            "beneficiary": beneficiary,
            "code": project_code,
            "source": file_name,
            "generatedAt": datetime.utcnow().isoformat() + "Z",
            "uploaded": True,
        },
        "kpis": {
            "eligibleTotal": eligible_total,
            "executedTotal": executed_total,
            "executionRate": round((executed_total / eligible_total), 4) if eligible_total else 0,
            "hoursTotal": hours_total,
            "collaboratorsTotal": len(people_hours),
        },
        "financial": {
            "idtEligibleByWp": round_rows(sorted(idt_eligible_by_wp.items(), key=lambda item: str(item[0]))),
            "executedByWpFromHours": round_rows(sorted(executed_by_wp.items(), key=lambda item: str(item[0]))),
            "approvedByWpRubrica": [],
        },
        "movements": {
            "files": [],
            "records": [],
        },
        "rules": {
            "eligibleMode": eligible_mode,
        },
        "time": {
            "months": months,
            "records": sorted(records, key=lambda item: (item["monthIndex"], item["person"], item["wp"])),
        },
    }
