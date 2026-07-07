from collections import defaultdict
from pathlib import Path
import re
from zipfile import BadZipFile


def fallback_movement_mapping(order_number, signature, signature_candidates, rule):
    candidates = list(signature_candidates.get(signature, []))
    if not candidates:
        return None
    ranges = rule.get("movementRules", {}).get("wpOrderRanges") or []
    range_match = next((item for item in ranges if item.get("min", 0) <= order_number <= item.get("max", 999999)), None)
    if range_match:
        candidates = [row for row in candidates if row.get("wp") == range_match.get("wp")] or candidates
    if len(candidates) != 1:
        return None
    row = candidates[0]
    return {
        "wp": row["wp"],
        "tipologia": row.get("tipologia"),
        "subtipo": row.get("subtipo"),
        "rubrica": row.get("rubrica"),
        "description": row.get("description"),
        "signature": signature,
    }


def generic_mapping_from_signature(signature, clean_value):
    parts = [str(clean_value(part)).strip() for part in str(signature or "").split(" / ") if str(clean_value(part)).strip()]
    if not parts:
        return None
    return {
        "wp": "",
        "tipologia": parts[0] if len(parts) >= 1 else "",
        "subtipo": " / ".join(parts[1:-1]) if len(parts) >= 3 else "",
        "rubrica": parts[-1] if len(parts) >= 2 else "",
        "description": "",
        "signature": signature,
    }


def build_movement_paths(source, rule, load_manifest_fn):
    movement_rule = rule.get("movementRules", {})
    if not movement_rule.get("enabled"):
        return []
    manifest_path = movement_rule.get("manifestPath")
    if manifest_path:
        manifest = load_manifest_fn(manifest_path)
        selected = []
        for folder in manifest.get("pedido_folders", []):
            movement = folder.get("movement_workbook")
            if not movement:
                continue
            selected.append(Path(movement["full_path"]))
        return selected
    company_root = source.parent
    pattern = movement_rule.get("filePattern", "**/fpp_movimentos.xlsx")
    candidates = sorted(company_root.rglob(pattern))
    grouped = defaultdict(list)
    for path in candidates:
        pedido_key = parse_payment_request_key_from_path(path, company_root)
        if pedido_key is None:
            continue
        grouped[pedido_key].append(path)

    selected = []
    for _, paths in grouped.items():
        def rank(path):
            name = path.stem.lower()
            exact = 1 if name == "fpp_movimentos" else 0
            clean_bonus = 0 if any(token in name for token in ("anotado", "amostra")) else 1
            version_match = re.search(r"_v(\d+)$", name)
            version = int(version_match.group(1)) if version_match else (-1 if exact else 0)
            depth = -len(path.relative_to(company_root).parts)
            return (clean_bonus, exact, version, depth, name)

        selected.append(sorted(paths, key=rank)[-1])

    return sorted(selected)


def build_pessoal_paths(source, rule, load_manifest_fn):
    movement_rule = rule.get("movementRules", {})
    manifest_path = movement_rule.get("manifestPath")
    if manifest_path:
        manifest = load_manifest_fn(manifest_path)
        selected = []
        for folder in manifest.get("pedido_folders", []):
            rh_workbook = folder.get("rh_workbook")
            if not rh_workbook:
                continue
            selected.append(Path(rh_workbook["full_path"]))
        return selected
    company_root = source.parent
    candidates = sorted(company_root.rglob("fpp_idt_pessoal*.xlsx"))
    grouped = defaultdict(list)
    for path in candidates:
        pedido_key = parse_payment_request_key_from_path(path, company_root)
        if pedido_key is None:
            continue
        grouped[pedido_key].append(path)

    selected = []
    for _, paths in grouped.items():
        def rank(path):
            name = path.stem.lower()
            exact = 1 if name == "fpp_idt_pessoal" else 0
            clean_bonus = 0 if any(token in name for token in ("anotado", "amostra")) else 1
            vf_bonus = 1 if "vf" in name else 0
            depth = -len(path.relative_to(company_root).parts)
            return (clean_bonus, exact, vf_bonus, depth, name)

        selected.append(sorted(paths, key=rank)[-1])

    return sorted(selected)


def build_movement_manifest_summary(rule, load_manifest_fn, resolve_source_path_fn, clean_value):
    movement_rule = rule.get("movementRules", {})
    manifest_path = movement_rule.get("manifestPath")
    if not manifest_path:
        return None
    manifest = load_manifest_fn(manifest_path)
    pedido_rows = []
    for folder in manifest.get("pedido_folders", []):
        if folder.get("pedido_number") is None and not folder.get("files"):
            continue
        pedido_rows.append(
            {
                "folderName": clean_value(folder.get("folder_name")),
                "pedidoNumber": folder.get("pedido_number"),
                "rhWorkbook": clean_value((folder.get("rh_workbook") or {}).get("name")),
                "movementWorkbook": clean_value((folder.get("movement_workbook") or {}).get("name")),
                "movementCandidates": [clean_value(item.get("name")) for item in folder.get("movement_candidates", [])],
                "comprovantesWorkbook": clean_value((folder.get("comprovantes_workbook") or {}).get("name")),
            }
        )
    return {
        "path": str(resolve_source_path_fn(manifest_path)),
        "rootPath": manifest.get("root_path"),
        "rootWorkbooks": [clean_value(item.get("name")) for item in manifest.get("root_workbooks", [])],
        "pedidos": pedido_rows,
    }


def movement_record_key(row, executed_amount, date_value, clean_value, dedupe_mode="full"):
    doc_date = date_value.isoformat() if hasattr(date_value, "isoformat") else str(date_value or "")
    if dedupe_mode == "invoice_order_amount_date":
        return (
            str(clean_value(row[3])),
            str(clean_value(row[7])),
            doc_date,
            round(executed_amount, 2),
        )
    return (
        str(clean_value(row[3])),
        str(clean_value(row[5])),
        str(clean_value(row[7])),
        doc_date,
        str(clean_value(row[10])),
        str(clean_value(row[11])),
        round(executed_amount, 2),
        str(clean_value(row[18])),
    )


def movement_field_indexes():
    return {
        "inv_ordem": 3,
        "doc_desc": 5,
        "doc_nr": 7,
        "doc_data": 8,
        "doc_supplier": 11,
        "doc_val_inv": 14,
        "doc_val_eleg": 15,
        "ff_data": 19,
        "cert_val_eleg": 25,
    }


def movement_audit_value_field(rule):
    movement_rule = rule.get("movementRules", {})
    audit_matrix = movement_rule.get("auditMatrix", {})
    return audit_matrix.get("valueField", "doc_val_inv")


def movement_grouped_rubrica(order_number, mapped_rubrica, rule, clean_value):
    movement_rule = rule.get("movementRules", {})
    for rubrica, order_numbers in (movement_rule.get("rubricaOrderGroups") or {}).items():
        if order_number in set(order_numbers or []):
            return clean_value(rubrica)
    return clean_value(mapped_rubrica)


def parse_movement_files(
    paths,
    order_maps_by_path,
    signature_candidates,
    project_months,
    rule,
    *,
    open_workbook_fn,
    find_sheet_name_fn,
    clean_value,
    numeric_value,
    month_label_from_date_fn,
    parse_payment_request_key_fn,
):
    movement_rule = rule.get("movementRules", {})
    if not movement_rule.get("enabled"):
        return []

    records = []
    seen = set()
    data_start_row = movement_rule.get("dataStartRow", 5)
    executed_field = movement_rule.get("executedField", "cert_val_eleg")
    fallback_field = movement_rule.get("fallbackExecutedField", "doc_val_eleg")
    date_field = movement_rule.get("dateField", "doc_data")
    dedupe_mode = movement_rule.get("dedupeMode", "full")
    field_indexes = movement_field_indexes()

    for path in paths:
        try:
            wb = open_workbook_fn(path, data_only=True, read_only=True)
        except (BadZipFile, OSError, PermissionError):
            continue
        ws = wb[find_sheet_name_fn(wb, movement_rule.get("sheetName", "Mapa"))]
        current_order_map = order_maps_by_path.get(str(path), {})
        for row in ws.iter_rows(min_row=data_start_row, values_only=True):
            if not any(value is not None for value in row):
                continue
            inv_ordem = clean_value(row[field_indexes["inv_ordem"]])
            if not inv_ordem:
                continue
            order_text = str(inv_ordem).split(" / ", 1)[0].strip()
            if not order_text.isdigit():
                continue
            order_number = int(order_text)
            mapped = current_order_map.get(order_number)
            if not mapped and " / " in str(inv_ordem):
                signature = str(inv_ordem).split(" / ", 1)[1].strip()
                mapped = fallback_movement_mapping(order_number, signature, signature_candidates, rule)
                if not mapped:
                    mapped = generic_mapping_from_signature(signature, clean_value)
            if not mapped:
                continue
            executed_amount = numeric_value(row[field_indexes.get(executed_field, 25)])
            if not executed_amount:
                executed_amount = numeric_value(row[field_indexes.get(fallback_field, 15)])
            if not executed_amount:
                continue
            doc_eligible = numeric_value(row[field_indexes.get("doc_val_eleg", 15)])
            cert_eligible = numeric_value(row[field_indexes.get("cert_val_eleg", 25)])
            investment_amount = numeric_value(row[field_indexes.get("doc_val_inv", 14)])
            date_value = row[field_indexes.get(date_field, 8)]
            period = month_label_from_date_fn(date_value)
            if not period:
                continue
            pedido = parse_payment_request_key_fn(clean_value(path.parent.name))
            dedupe = movement_record_key(row, executed_amount, date_value, clean_value, dedupe_mode)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            rubrica = movement_grouped_rubrica(order_number, mapped.get("rubrica") or "", rule, clean_value)
            project_months.add(period)
            records.append(
                {
                    "wp": mapped["wp"],
                    "tipologia": mapped.get("tipologia") or "",
                    "subtipo": mapped.get("subtipo") or "",
                    "rubrica": rubrica,
                    "month": period,
                    "date": date_value.date().isoformat() if hasattr(date_value, "date") else str(date_value),
                    "executed": round(executed_amount, 2),
                    "investmentAmount": round(investment_amount, 2),
                    "docEligible": round(doc_eligible, 2),
                    "certEligible": round(cert_eligible, 2),
                    "orderNumber": order_number,
                    "description": clean_value(row[field_indexes["doc_desc"]]),
                    "documentNumber": clean_value(row[field_indexes["doc_nr"]]),
                    "supplier": clean_value(row[field_indexes["doc_supplier"]]),
                    "pedido": pedido,
                    "sourceFile": clean_value(path.parent.name),
                }
            )
    return records


def parse_movement_investment_rows(
    paths,
    rule,
    *,
    open_workbook_fn,
    find_sheet_name_fn,
    clean_value,
    numeric_value,
    parse_payment_request_key_fn,
):
    movement_rule = rule.get("movementRules", {})
    if not movement_rule.get("enabled"):
        return []

    rows = []
    seen = set()
    data_start_row = movement_rule.get("dataStartRow", 5)
    field_indexes = movement_field_indexes()
    field_indexes.update({"doc_nr": 7})
    audit_value_field = movement_audit_value_field(rule)

    for path in paths:
        try:
            wb = open_workbook_fn(path, data_only=True, read_only=True)
        except (BadZipFile, OSError, PermissionError):
            continue
        ws = wb[find_sheet_name_fn(wb, movement_rule.get("sheetName", "Mapa"))]
        pedido = parse_payment_request_key_fn(clean_value(path.parent.name))
        if not pedido:
            continue
        for row in ws.iter_rows(min_row=data_start_row, values_only=True):
            if not any(value is not None for value in row):
                continue
            inv_ordem = clean_value(row[field_indexes["inv_ordem"]])
            if not inv_ordem:
                continue
            order_text = str(inv_ordem).split(" / ", 1)[0].strip()
            if not order_text.isdigit():
                continue
            order_number = int(order_text)
            audit_amount = numeric_value(row[field_indexes.get(audit_value_field, field_indexes["doc_val_inv"])])
            if not audit_amount:
                continue
            doc_number = clean_value(row[field_indexes["doc_nr"]]) if field_indexes["doc_nr"] < len(row) else ""
            doc_date = row[field_indexes["doc_data"]] if field_indexes["doc_data"] < len(row) else None
            date_key = doc_date.isoformat() if hasattr(doc_date, "isoformat") else str(doc_date or "")
            dedupe = (pedido, order_number, doc_number, date_key, round(audit_amount, 2), audit_value_field)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            rows.append(
                {
                    "orderNumber": order_number,
                    "pedido": pedido,
                    "investmentAmount": round(audit_amount, 2),
                    "valueField": audit_value_field,
                }
            )
    return rows


def parse_payment_request_key_from_path(path, company_root):
    try:
        relative = path.relative_to(company_root)
    except ValueError:
        return None
    if not relative.parts:
        return None
    return parse_payment_request_key(relative.parts[0])


def parse_payment_request_key(value):
    if value is None:
        return None
    match = re.search(r"(?:PTRI|PP)\s*(?:n[ºo]\s*)?(\d+)", str(value), re.IGNORECASE)
    if not match:
        return None
    return f"PP{int(match.group(1))}"
