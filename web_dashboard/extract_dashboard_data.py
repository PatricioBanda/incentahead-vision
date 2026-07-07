from collections import defaultdict
from datetime import datetime
from json import dump, load
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import re
import shutil
import sys
from zipfile import BadZipFile

import openpyxl

BASE_DIR = Path(__file__).resolve().parent
RULES = BASE_DIR / "workbook-rules.json"
OUT = BASE_DIR / "dashboard-data.json"
OUT_JS = BASE_DIR / "dashboard-data.js"
SOURCE_CACHE_DIR = BASE_DIR / "_source_cache"
MANIFEST_CACHE = {}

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

MONTH_NAMES = {value: key for key, value in MONTH_ORDER.items()}


def num(value):
    return value if isinstance(value, (int, float)) else 0


def clean(value):
    if not isinstance(value, str):
        return value
    if not any(marker in value for marker in ("Ã", "Â", "â", "€", "™")):
        return value
    try:
        return value.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return value


def normalize_label(value):
    value = clean(value)
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().lower().split())


def rounded_rows(items):
    return [{"name": str(clean(name)), "value": round(value, 2)} for name, value in items if name is not None and value]


def collaborator_name(value):
    value = clean(value)
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value.startswith("AG") or " - " not in value:
        return None
    code, name = value.split(" - ", 1)
    return name.strip() or code.strip()


def is_month_header(value, contains_text):
    value = clean(value)
    return isinstance(value, str) and contains_text.lower() in value.lower()


def month_label(year, month):
    if year is None or month is None:
        return None
    month_text = str(month).strip()
    month_key = month_text.lower()
    if not month_text or month_text == "0" or month_key == "none" or month_key not in MONTH_ORDER:
        return None
    return f"{int(year)} {month_text}"


def month_sort_key(value):
    year, month = value.split(" ", 1)
    return int(year), MONTH_ORDER.get(month.lower(), 99)


def month_label_from_date(value):
    if not hasattr(value, "year") or not hasattr(value, "month"):
        return None
    return month_label(value.year, MONTH_NAMES.get(int(value.month)))


def period_key(year, month):
    return int(year) * 100 + int(month)


def month_key_from_label(value):
    year, month = value.split(" ", 1)
    return period_key(int(year), MONTH_ORDER.get(month.lower(), 99))


def find_beneficiary(capa):
    for row in range(13, 90):
        if clean(capa[f"A{row}"].value) == "x":
            return clean(capa[f"B{row}"].value)
    return ""


def resolve_source_path(path_text):
    path = Path(path_text)
    if path.is_absolute():
        return path
    return (BASE_DIR / path).resolve()


def cache_paths_for_source(source_path):
    digest = hashlib.md5(str(source_path).encode("utf-8")).hexdigest()[:12]
    cache_file = SOURCE_CACHE_DIR / f"{digest}_{source_path.name}"
    meta_file = SOURCE_CACHE_DIR / f"{digest}_{source_path.stem}.json"
    return cache_file, meta_file


def workbook_access_path(path_text):
    source_path = resolve_source_path(path_text)
    SOURCE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file, meta_file = cache_paths_for_source(source_path)

    try:
        source_stat = source_path.stat()
        source_meta = {
            "source_path": str(source_path),
            "size": source_stat.st_size,
            "mtime_ns": source_stat.st_mtime_ns,
        }
    except OSError:
        source_meta = None

    if cache_file.exists() and meta_file.exists() and source_meta:
        try:
            cached_meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cached_meta = None
        if cached_meta == source_meta:
            return cache_file

    try:
        shutil.copy2(source_path, cache_file)
        if source_meta:
            meta_file.write_text(json.dumps(source_meta, indent=2), encoding="utf-8")
        return cache_file
    except OSError:
        if cache_file.exists():
            return cache_file
        return source_path


def load_manifest(path_text):
    path = resolve_source_path(path_text)
    cache_key = str(path)
    if cache_key not in MANIFEST_CACHE:
        with path.open("r", encoding="utf-8") as handle:
            MANIFEST_CACHE[cache_key] = load(handle)
    return MANIFEST_CACHE[cache_key]


def parse_period_header(label):
    if not isinstance(label, str):
        return None
    text = clean(label)
    match = re.search(r"(\d+)[Âººo]?\s*PP\s*\((\d{2})-(\d{4})\s*a\s*(\d{2})-(\d{4})\)", text, re.IGNORECASE)
    if not match:
        return None
    number = int(match.group(1))
    start_month = int(match.group(2))
    start_year = int(match.group(3))
    end_month = int(match.group(4))
    end_year = int(match.group(5))
    return {
        "key": f"PP{number}",
        "label": text.strip(),
        "order": number,
        "startKey": period_key(start_year, start_month),
        "endKey": period_key(end_year, end_month),
    }


def parse_payment_request_key(label):
    if not isinstance(label, str):
        return None
    text = clean(label)
    match = re.search(r"PTRI\s*n[Âºo]?\s*(\d+)", text, re.IGNORECASE)
    if not match:
        return None
    return f"PP{int(match.group(1))}"


def payment_request_key_from_path(path, company_root):
    current = path.parent
    company_root = Path(company_root).resolve()
    while True:
        key = parse_payment_request_key(clean(current.name))
        if key:
            return key
        if current == company_root or current.parent == current:
            return None
        current = current.parent


def merge_dict(base, override):
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_dict(result[key], value)
        else:
            result[key] = value
    return result


def eligible_value(row, policy):
    original_idx = policy.get("originalColumnIndex")
    changed_idx = policy.get("changedColumnIndex")
    original = num(row[original_idx]) if original_idx is not None and original_idx < len(row) else 0
    changed = num(row[changed_idx]) if changed_idx is not None and changed_idx < len(row) else 0
    mode = policy["mode"]

    if mode == "changed_only":
        return changed
    if mode == "original_only":
        return original
    if mode == "prefer_changed_else_original":
        return changed if changed else original
    return changed if changed else original


def display_eligible_value(row, policy, line_display_mode):
    original_idx = policy.get("originalColumnIndex")
    changed_idx = policy.get("changedColumnIndex")
    original = num(row[original_idx]) if original_idx is not None and original_idx < len(row) else 0
    changed = num(row[changed_idx]) if changed_idx is not None and changed_idx < len(row) else 0

    if line_display_mode == "visible_changed_else_blank":
        return changed if changed else 0
    if line_display_mode == "changed_only":
        return changed
    if line_display_mode == "original_only":
        return original
    return eligible_value(row, policy)


def find_investment_layout(ws, invest_rule):
    header_row = invest_rule.get("headerRow")
    header_values = None

    if header_row:
        header_values = [clean(value) for value in next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True))]
    else:
        for row_num in range(1, 16):
            values = [clean(value) for value in next(ws.iter_rows(min_row=row_num, max_row=row_num, values_only=True))]
            labels = [normalize_label(value) for value in values]
            if "wp" in labels and "tipologia" in labels and any(label.startswith("investimento elegível") for label in labels):
                header_row = row_num
                header_values = values
                break

    if not header_row or header_values is None:
        raise ValueError(f"Could not detect investment header row in sheet '{ws.title}'")

    labels = [normalize_label(value) for value in header_values]

    def find_col(aliases):
        normalized_aliases = [normalize_label(a) for a in aliases]
        for idx, label in enumerate(labels):
            if any(alias in label for alias in normalized_aliases):
                return idx
        return None

    # Discover indices based on common aliases
    wp_idx = find_col(["wp", "ativid", "work pack"])
    tipo_idx = find_col(["tipologia", "tipo"])
    subtipo_idx = find_col(["subtipo"])
    rubrica_idx = find_col(["rubrica"])
    desc_idx = find_col(["descri", "item", "designa"])
    
    # Find eligible columns (often two: original and revised)
    eligible_indices = [idx for idx, label in enumerate(labels) if "eleg" in label and "invest" in label]
    original_idx = eligible_indices[0] if eligible_indices else invest_rule.get("eligibleValue", {}).get("originalColumnIndex")
    changed_idx = eligible_indices[1] if len(eligible_indices) > 1 else invest_rule.get("eligibleValue", {}).get("changedColumnIndex")

    layout = {
        "headerRow": header_row,
        "startRow": header_row + 1,
        "wpColumnIndex": wp_idx if wp_idx is not None else invest_rule.get("wpColumnIndex"),
        "tipologiaColumnIndex": tipo_idx if tipo_idx is not None else invest_rule.get("tipologiaColumnIndex"),
        "subtipoColumnIndex": subtipo_idx if subtipo_idx is not None else invest_rule.get("subtipoColumnIndex"),
        "rubricaColumnIndex": rubrica_idx if rubrica_idx is not None else invest_rule.get("rubricaColumnIndex"),
        "descriptionColumnIndex": desc_idx if desc_idx is not None else invest_rule.get("descriptionColumnIndex"),
        "eligibleValue": dict(invest_rule["eligibleValue"]),
    }
    layout["eligibleValue"]["originalColumnIndex"] = original_idx
    layout["eligibleValue"]["changedColumnIndex"] = changed_idx
    return layout


def build_investment_details(ws, rule):
    invest_rule = rule["investmentRules"]
    if invest_rule.get("autoDetectLayout", True):
        invest_rule = merge_dict(invest_rule, find_investment_layout(ws, invest_rule))
    type_col = invest_rule["tipologiaColumnIndex"]
    wp_col = invest_rule["wpColumnIndex"]
    subtipo_col = invest_rule.get("subtipoColumnIndex")
    rubric_col = invest_rule["rubricaColumnIndex"]
    desc_col = invest_rule.get("descriptionColumnIndex")
    idt_value = invest_rule["idtTipologiaValue"]
    personnel_value = invest_rule["personnelRubricaValue"]
    line_display_mode = invest_rule.get("lineDisplayMode", "analytic")

    idt_eligible_by_wp = defaultdict(float)
    rh_eligible_by_wp = defaultdict(float)
    idt_eligible_by_rubrica = defaultdict(float)
    idt_rows = []
    all_rows = []
    exclusion_log = []

    for row in ws.iter_rows(min_row=invest_rule["startRow"], values_only=True):
        wp = clean(row[wp_col])
        tipologia = clean(row[type_col])
        rubrica = clean(row[rubric_col])
        eligible = eligible_value(row, invest_rule["eligibleValue"])
        display_eligible = display_eligible_value(row, invest_rule["eligibleValue"], line_display_mode)
        subtipo = str(clean(row[subtipo_col])) if subtipo_col is not None and subtipo_col < len(row) and row[subtipo_col] is not None else ""
        description = str(clean(row[desc_col])) if desc_col is not None and desc_col < len(row) and row[desc_col] is not None else ""

        # Audit log for skipped rows (e.g., missing WP or zero eligible amount)
        if not wp:
            exclusion_log.append({"type": "investment_row", "reason": "missing_wp", "row_data": list(row)})
        elif not display_eligible:
            exclusion_log.append({"type": "investment_row", "reason": "zero_eligible_after_mode", "wp": wp, "row_data": list(row)})
        
        # Only process rows that have a WP and a non-zero eligible amount for display
        if wp and display_eligible:
            all_rows.append(
                {
                    "wp": str(wp),
                    "tipologia": str(tipologia) if tipologia is not None else "",
                    "subtipo": subtipo,
                    "rubrica": str(rubrica) if rubrica is not None else "",
                    "description": description,
                    "eligible": round(display_eligible, 2),
                }
            )
        # IDT-specific processing (can be separate from display logic)
        if wp and tipologia == idt_value:
            idt_eligible_by_wp[wp] += eligible
            idt_eligible_by_rubrica[rubrica] += eligible
            if eligible:
                idt_rows.append(
                    {
                        "wp": str(wp),
                        "tipologia": str(tipologia),
                        "subtipo": subtipo,
                        "rubrica": str(rubrica) if rubrica is not None else "",
                        "description": description,
                        "eligible": round(eligible, 2),
                    }
                )
        if wp and tipologia == idt_value and rubrica == personnel_value:
            rh_eligible_by_wp[wp] += eligible

    return idt_eligible_by_wp, rh_eligible_by_wp, idt_eligible_by_rubrica, idt_rows, all_rows, exclusion_log


def normalize_investment_signature(tipologia, subtipo, rubrica):
    parts = [str(clean(tipologia or "")).strip()]
    subtipo = str(clean(subtipo or "")).strip()
    rubrica = str(clean(rubrica or "")).strip()
    if subtipo:
        parts.append(subtipo)
    if rubrica:
        parts.append(rubrica)
    return " / ".join(part for part in parts if part)


def parse_reference_orders(reference_ws):
    orders = []
    for row in reference_ws.iter_rows(values_only=True):
        raw = clean(row[4] if len(row) > 4 else None)
        if not isinstance(raw, str):
            continue
        text = raw.strip()
        if " / " not in text:
            continue
        first, rest = text.split(" / ", 1)
        if not first.strip().isdigit():
            continue
        orders.append({"orderNumber": int(first.strip()), "signature": rest.strip()})
    return orders


def find_sheet_name(wb, preferred_name):
    if preferred_name in wb.sheetnames:
        return preferred_name
    preferred_clean = str(clean(preferred_name or "")).strip().lower()
    for name in wb.sheetnames:
        if str(clean(name)).strip().lower() == preferred_clean:
            return name
    for name in wb.sheetnames:
        cleaned = str(clean(name)).strip().lower()
        if preferred_clean and preferred_clean in cleaned:
            return name
    return wb.sheetnames[0] if wb.sheetnames else None


def build_personnel_order_map(reference_ws, investment_rows, rule):
    reference_orders = parse_reference_orders(reference_ws)
    personnel_value = rule["investmentRules"]["personnelRubricaValue"]
    personnel_rows = [row for row in investment_rows if row.get("rubrica") == personnel_value]
    ranges = rule.get("movementRules", {}).get("personnelWpOrderRanges") or rule.get("movementRules", {}).get("wpOrderRanges") or []
    order_map = {}
    unique_personnel_wps = sorted({row.get("wp") for row in personnel_rows if row.get("wp")})

    if not ranges and len(unique_personnel_wps) > 1 and personnel_rows:
        sorted_rows = sorted(
            personnel_rows,
            key=lambda item: (
                int(str(item.get("wp", "")).replace("WP", "")) if str(item.get("wp", "")).startswith("WP") else 999,
                clean(item.get("subtipo")),
            ),
        )
        grouped_rows = []
        current_wp = None
        for row in sorted_rows:
            if row.get("wp") != current_wp:
                grouped_rows.append([])
                current_wp = row.get("wp")
            grouped_rows[-1].append(row)

        if reference_orders and len(reference_orders) % len(unique_personnel_wps) == 0:
            block_size = len(reference_orders) // len(unique_personnel_wps)
            for index, rows in enumerate(grouped_rows):
                block = reference_orders[index * block_size : (index + 1) * block_size]
                used = set()
                for row in rows:
                    target_signature = clean(row.get("subtipo"))
                    exact = next(
                        (
                            ref
                            for ref in block
                            if ref["orderNumber"] not in used
                            and clean(ref.get("signature")) == target_signature
                        ),
                        None,
                    )
                    if not exact:
                        continue
                    used.add(exact["orderNumber"])
                    order_map[exact["orderNumber"]] = {
                        "wp": row.get("wp"),
                        "tipologia": row.get("tipologia") or "IDT",
                        "subtipo": row.get("subtipo") or target_signature,
                        "rubrica": row.get("rubrica") or personnel_value,
                        "description": row.get("description") or "",
                    }
            if order_map:
                return order_map

        ref_index = 0
        for rows in grouped_rows:
            for row in rows:
                target_signature = clean(row.get("subtipo"))
                while ref_index < len(reference_orders) and clean(reference_orders[ref_index].get("signature")) != target_signature:
                    ref_index += 1
                if ref_index >= len(reference_orders):
                    continue
                order_number = reference_orders[ref_index]["orderNumber"]
                order_map[order_number] = {
                    "wp": row.get("wp"),
                    "tipologia": row.get("tipologia") or "IDT",
                    "subtipo": row.get("subtipo") or target_signature,
                    "rubrica": row.get("rubrica") or personnel_value,
                    "description": row.get("description") or "",
                }
                ref_index += 1
        if order_map:
            return order_map

    for ref in reference_orders:
        order_number = ref["orderNumber"]
        subtype_signature = clean(ref.get("signature"))
        range_match = next((item for item in ranges if item.get("min", 0) <= order_number <= item.get("max", 999999)), None)
        if range_match:
            candidates = [row for row in personnel_rows if row.get("wp") == range_match.get("wp")]
            target_wp = range_match.get("wp")
        else:
            exact_candidates = [row for row in personnel_rows if clean(row.get("subtipo")) == subtype_signature]
            if len(unique_personnel_wps) == 1 and personnel_rows:
                target_wp = unique_personnel_wps[0]
                candidates = [row for row in personnel_rows if row.get("wp") == target_wp]
            elif len(exact_candidates) == 1:
                target_wp = exact_candidates[0].get("wp")
                candidates = exact_candidates
            else:
                continue

        exact_match = next((row for row in candidates if clean(row.get("subtipo")) == subtype_signature), None)
        row = exact_match or (candidates[0] if candidates else None)
        order_map[order_number] = {
            "wp": target_wp,
            "tipologia": row.get("tipologia") if row else "IDT",
            "subtipo": row.get("subtipo") if row else subtype_signature,
            "rubrica": row.get("rubrica") if row else personnel_value,
            "description": row.get("description") if row else "",
        }

    return order_map


def build_order_map(reference_ws, investment_rows, rule):
    reference_orders = parse_reference_orders(reference_ws)
    visible_rows = []
    for index, row in enumerate(investment_rows):
        signature = normalize_investment_signature(row.get("tipologia"), row.get("subtipo"), row.get("rubrica"))
        if signature and row.get("rubrica") != "Custos com pessoal":
            visible_rows.append({**row, "signature": signature, "_seq": index})
    visible_rows.sort(
        key=lambda row: (
            int(str(row["wp"]).replace("WP", "")) if str(row.get("wp", "")).startswith("WP") else 999,
            row["_seq"],
        )
    )

    wp_groups = []
    current_wp = None
    for row in visible_rows:
        if row["wp"] != current_wp:
            wp_groups.append([])
            current_wp = row["wp"]
        wp_groups[-1].append(row)

    movement_rule = rule.get("movementRules", {})
    order_ranges = movement_rule.get("wpOrderRanges") or []
    order_map = {}
    for rows in wp_groups:
        wp_code = rows[0]["wp"]
        block = reference_orders
        if order_ranges:
          range_match = next((item for item in order_ranges if item.get("wp") == wp_code), None)
          if range_match:
              lower = range_match.get("min", 0)
              upper = range_match.get("max", 999999)
              block = [ref for ref in reference_orders if lower <= ref["orderNumber"] <= upper]
        ref_index = 0
        for row in rows:
            while ref_index < len(block) and block[ref_index]["signature"] != row["signature"]:
                ref_index += 1
            if ref_index >= len(block):
                continue
            order_map[block[ref_index]["orderNumber"]] = {
                "wp": row["wp"],
                "tipologia": row.get("tipologia"),
                "subtipo": row.get("subtipo"),
                "rubrica": row.get("rubrica"),
                "description": row.get("description"),
                "signature": row["signature"],
            }
            ref_index += 1
    return order_map


def build_signature_candidates(investment_rows):
    candidates = defaultdict(list)
    for row in investment_rows:
        if row.get("rubrica") == "Custos com pessoal":
            continue
        signature = normalize_investment_signature(row.get("tipologia"), row.get("subtipo"), row.get("rubrica"))
        if signature:
            candidates[signature].append(row)
    return candidates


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


def generic_mapping_from_signature(signature):
    parts = [str(clean(part)).strip() for part in str(signature or "").split(" / ") if str(clean(part)).strip()]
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


def build_movement_paths(source, rule):
    movement_rule = rule.get("movementRules", {})
    if not movement_rule.get("enabled"):
        return []
    manifest_path = movement_rule.get("manifestPath")
    if manifest_path:
        manifest = load_manifest(manifest_path)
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
        pedido_key = payment_request_key_from_path(path, company_root)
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


def build_pessoal_paths(source, rule):
    movement_rule = rule.get("movementRules", {})
    manifest_path = movement_rule.get("manifestPath")
    if manifest_path:
        manifest = load_manifest(manifest_path)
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
        pedido_key = payment_request_key_from_path(path, company_root)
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


def build_movement_manifest_summary(rule):
    movement_rule = rule.get("movementRules", {})
    manifest_path = movement_rule.get("manifestPath")
    if not manifest_path:
        return None
    manifest = load_manifest(manifest_path)
    pedido_rows = []
    for folder in manifest.get("pedido_folders", []):
        if folder.get("pedido_number") is None and not folder.get("files"):
            continue
        pedido_rows.append(
            {
                "folderName": clean(folder.get("folder_name")),
                "pedidoNumber": folder.get("pedido_number"),
                "rhWorkbook": clean((folder.get("rh_workbook") or {}).get("name")),
                "movementWorkbook": clean((folder.get("movement_workbook") or {}).get("name")),
                "movementCandidates": [clean(item.get("name")) for item in folder.get("movement_candidates", [])],
                "comprovantesWorkbook": clean((folder.get("comprovantes_workbook") or {}).get("name")),
            }
        )
    return {
        "path": str(resolve_source_path(manifest_path)),
        "rootPath": manifest.get("root_path"),
        "rootWorkbooks": [clean(item.get("name")) for item in manifest.get("root_workbooks", [])],
        "pedidos": pedido_rows,
    }


def parse_pessoal_files(paths, order_map):
    records = []
    seen = set()
    field_indexes = {
        "pedido": 1,
        "inv_ordem": 2,
        "person": 3,
        "month_ref": 4,
        "eligible": 8,
        "certified": 12,
    }

    for path in paths:
        try:
            wb = openpyxl.load_workbook(workbook_access_path(path), data_only=True, read_only=True)
        except (BadZipFile, OSError, PermissionError):
            continue

        sheet_name = "Mapa" if "Mapa" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]
        fallback_pedido = parse_payment_request_key(clean(path.parent.name))
        for row in ws.iter_rows(min_row=4, values_only=True):
            if not any(value is not None for value in row):
                continue

            pedido_value = row[field_indexes["pedido"]] if field_indexes["pedido"] < len(row) else None
            if pedido_value is None or str(pedido_value).strip() == "":
                if not fallback_pedido:
                    continue
                period_key_name = fallback_pedido
            else:
                try:
                    pedido_number = int(float(pedido_value))
                except (TypeError, ValueError):
                    continue
                period_key_name = f"PP{pedido_number}"

            inv_ordem = clean(row[field_indexes["inv_ordem"]] if field_indexes["inv_ordem"] < len(row) else None)
            if not inv_ordem:
                continue
            order_text = str(inv_ordem).split(" / ", 1)[0].strip()
            if not order_text.isdigit():
                continue
            order_number = int(order_text)
            mapped = order_map.get(order_number)
            if not mapped or not mapped.get("wp"):
                continue

            executed_amount = num(row[field_indexes["certified"]] if field_indexes["certified"] < len(row) else None)
            if not executed_amount:
                executed_amount = num(row[field_indexes["eligible"]] if field_indexes["eligible"] < len(row) else None)
            if not executed_amount:
                continue

            person = clean(row[field_indexes["person"]] if field_indexes["person"] < len(row) else None)
            month_ref = clean(row[field_indexes["month_ref"]] if field_indexes["month_ref"] < len(row) else None)
            dedupe = (period_key_name, order_number, person, month_ref, round(executed_amount, 2))
            if dedupe in seen:
                continue
            seen.add(dedupe)

            records.append(
                {
                    "wp": mapped["wp"],
                    "pedido": period_key_name,
                    "executed": round(executed_amount, 2),
                    "orderNumber": order_number,
                    "person": person,
                    "sourceFile": clean(path.parent.name),
                }
            )

    return records


def movement_record_key(row, executed_amount, date_value, dedupe_mode="full"):
    doc_date = date_value.isoformat() if hasattr(date_value, "isoformat") else str(date_value or "")
    if dedupe_mode == "invoice_order_amount_date":
        return (
            str(clean(row[3])),
            str(clean(row[7])),
            doc_date,
            round(executed_amount, 2),
        )
    return (
        str(clean(row[3])),
        str(clean(row[5])),
        str(clean(row[7])),
        doc_date,
        str(clean(row[10])),
        str(clean(row[11])),
        round(executed_amount, 2),
        str(clean(row[18])),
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


def movement_grouped_rubrica(order_number, mapped_rubrica, rule):
    movement_rule = rule.get("movementRules", {})
    for rubrica, order_numbers in (movement_rule.get("rubricaOrderGroups") or {}).items():
        if order_number in set(order_numbers or []):
            return clean(rubrica)
    return clean(mapped_rubrica)


def parse_movement_files(paths, order_maps_by_path, signature_candidates, project_months, rule):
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
            wb = openpyxl.load_workbook(workbook_access_path(path), data_only=True, read_only=True)
        except (BadZipFile, OSError, PermissionError):
            continue
        ws = wb[find_sheet_name(wb, movement_rule.get("sheetName", "Mapa"))]
        current_order_map = order_maps_by_path.get(str(path), {})
        for row in ws.iter_rows(min_row=data_start_row, values_only=True):
            if not any(value is not None for value in row):
                continue
            inv_ordem = clean(row[field_indexes["inv_ordem"]])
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
                    mapped = generic_mapping_from_signature(signature)
            if not mapped:
                continue
            executed_amount = num(row[field_indexes.get(executed_field, 25)])
            if not executed_amount:
                executed_amount = num(row[field_indexes.get(fallback_field, 15)])
            if not executed_amount:
                continue
            doc_eligible = num(row[field_indexes.get("doc_val_eleg", 15)])
            cert_eligible = num(row[field_indexes.get("cert_val_eleg", 25)])
            investment_amount = num(row[field_indexes.get("doc_val_inv", 14)])
            date_value = row[field_indexes.get(date_field, 8)]
            period = month_label_from_date(date_value)
            if not period:
                continue
            pedido = parse_payment_request_key(clean(path.parent.name))
            dedupe = movement_record_key(row, executed_amount, date_value, dedupe_mode)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            rubrica = movement_grouped_rubrica(order_number, mapped.get("rubrica") or "", rule)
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
                      "description": clean(row[field_indexes["doc_desc"]]),
                      "documentNumber": clean(row[field_indexes["doc_nr"]]),
                      "supplier": clean(row[field_indexes["doc_supplier"]]),
                      "pedido": pedido,
                      "sourceFile": clean(path.parent.name),
                  }
              )
    return records


def parse_movement_investment_rows(paths, rule):
    movement_rule = rule.get("movementRules", {})
    if not movement_rule.get("enabled"):
        return []

    rows = []
    seen = set()
    data_start_row = movement_rule.get("dataStartRow", 5)
    field_indexes = movement_field_indexes()
    field_indexes.update({
        "doc_nr": 7,
    })
    audit_value_field = movement_audit_value_field(rule)

    for path in paths:
        try:
            wb = openpyxl.load_workbook(workbook_access_path(path), data_only=True, read_only=True)
        except (BadZipFile, OSError, PermissionError):
            continue
        ws = wb[find_sheet_name(wb, movement_rule.get("sheetName", "Mapa"))]
        pedido = parse_payment_request_key(clean(path.parent.name))
        if not pedido:
            continue
        for row in ws.iter_rows(min_row=data_start_row, values_only=True):
            if not any(value is not None for value in row):
                continue
            inv_ordem = clean(row[field_indexes["inv_ordem"]])
            if not inv_ordem:
                continue
            order_text = str(inv_ordem).split(" / ", 1)[0].strip()
            if not order_text.isdigit():
                continue
            order_number = int(order_text)
            audit_amount = num(row[field_indexes.get(audit_value_field, field_indexes["doc_val_inv"])])
            if not audit_amount:
                continue
            doc_number = clean(row[field_indexes["doc_nr"]]) if field_indexes["doc_nr"] < len(row) else ""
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


def parse_execution_blocks(ws, execution_rule=None, header_row=6, subheader_row=7):
    execution_rule = execution_rule or {}
    comparison_basis = execution_rule.get("comparisonBasis", {})
    comparison_mode = comparison_basis.get("mode", "")
    starts = []
    for col in range(7, ws.max_column + 1):
        value = ws.cell(header_row, col).value
        period = parse_period_header(value)
        if period:
            starts.append((col, period))
    if not starts:
        for col in range(7, ws.max_column + 1):
            value = clean(ws.cell(subheader_row, col).value)
            if isinstance(value, str):
                match = re.fullmatch(r"PP\s*(\d+)", value.strip(), re.IGNORECASE)
                if match:
                    number = int(match.group(1))
                    starts.append((col, {"key": f"PP{number}", "label": f"PP{number}", "order": number}))
    starts.sort(key=lambda item: item[1].get("order", 9999))
    blocks = []
    for index, (start_col, period) in enumerate(starts):
        end_col = (starts[index + 1][0] - 1) if index + 1 < len(starts) else ws.max_column
        eligible_col = None
        indirect_col = None
        support_col = None
        comparable_cols = []
        for col in range(start_col, end_col + 1):
            header_value = normalize_label(ws.cell(subheader_row, col).value)
            if header_value == normalize_label("Investimento Elegível") and eligible_col is None:
                eligible_col = col
            if header_value == normalize_label("Custos Indiretos") and indirect_col is None:
                indirect_col = col
            if header_value.startswith(normalize_label("Taxa de apoio")) and support_col is None:
                support_col = col
        if (
            comparison_mode == "columns_between_custos_indiretos_and_taxa_apoio"
            and indirect_col
            and support_col
            and support_col > indirect_col + 1
        ):
            comparable_cols = list(range(indirect_col + 1, support_col))
        if comparison_mode == "direct_period_column" and start_col:
            eligible_col = start_col
        if eligible_col:
            blocks.append(
                {
                    **period,
                    "startCol": start_col,
                    "endCol": end_col,
                    "eligibleCol": eligible_col,
                    "indirectCol": indirect_col,
                    "supportCol": support_col,
                    "comparableCols": comparable_cols,
                }
            )
    return blocks


def parse_execution_workbook(path, rule):
    wb = openpyxl.load_workbook(workbook_access_path(path), data_only=True, read_only=True)
    sheet_name = find_sheet_name(wb, rule["executionRules"].get("sheetName", "ExecuÃ§Ã£o"))
    ws = wb[sheet_name]
    comparison_mode = rule.get("executionRules", {}).get("comparisonBasis", {}).get("mode", "")
    periods = parse_execution_blocks(
        ws,
        execution_rule=rule.get("executionRules", {}),
        header_row=rule["executionRules"].get("headerRow", 6),
        subheader_row=rule["executionRules"].get("subheaderRow", 7),
    )
    wp_col = rule["executionRules"].get("wpColumn", 2)
    rubrica_col = rule["executionRules"].get("rubricaColumn", 5)
    start_row = rule["executionRules"].get("dataStartRow", 8)
    personnel = rule["investmentRules"]["personnelRubricaValue"]

    rh_source = defaultdict(lambda: defaultdict(float))
    other_source = defaultdict(lambda: defaultdict(float))
    totals = defaultdict(lambda: defaultdict(float))

    for row_idx in range(start_row, ws.max_row + 1):
        wp = clean(ws.cell(row_idx, wp_col).value)
        rubrica = clean(ws.cell(row_idx, rubrica_col).value)
        if not wp or not isinstance(wp, str) or not wp.startswith("WP") or not rubrica:
            continue
        category = "rh" if rubrica == personnel else "other"
        for period in periods:
            gross_amount = num(ws.cell(row_idx, period["eligibleCol"]).value)
            comparable_cols = period.get("comparableCols") or []
            if comparison_mode == "direct_period_column":
                amount = gross_amount
            elif comparable_cols:
                amount = round(sum(num(ws.cell(row_idx, col).value) for col in comparable_cols), 2)
            else:
                indirect_amount = num(ws.cell(row_idx, period["indirectCol"]).value) if period.get("indirectCol") else 0
                amount = gross_amount - indirect_amount if gross_amount else 0
            if not amount:
                continue
            if category == "rh":
                rh_source[str(wp)][period["key"]] += amount
            else:
                other_source[str(rubrica)][period["key"]] += amount
            totals[category][period["key"]] += amount
            totals["overall"][period["key"]] += amount

    return periods, rh_source, other_source, totals


def build_other_rebuilt(movement_records, periods, rule):
    grouping = rule.get("movementRules", {}).get("executionComparison", {}).get("groupBy", "rubrica")
    rebuilt = defaultdict(lambda: defaultdict(float))
    for movement in movement_records:
        period_key_name = parse_payment_request_key(movement.get("sourceFile"))
        if not period_key_name:
            continue
        if grouping == "wp":
            group_key = clean(movement.get("wp") or "")
        else:
            group_key = clean(movement.get("rubrica") or "")
        if not group_key:
            continue
        rebuilt[group_key][period_key_name] += movement["executed"]
    return rebuilt


def build_validation_matrix(source_map, rebuilt_map, periods, order=None):
    period_keys = [period["key"] for period in periods]
    names = sorted(set(source_map) | set(rebuilt_map))
    if order:
        order_map = {name: idx for idx, name in enumerate(order)}
        names.sort(key=lambda name: (order_map.get(name, 9999), name))
    rows = []
    for name in names:
        source_values = source_map.get(name, {})
        rebuilt_values = rebuilt_map.get(name, {})
        period_cells = []
        source_total = 0
        rebuilt_total = 0
        for period_key_name in period_keys:
            source_value = round(source_values.get(period_key_name, 0), 2)
            rebuilt_value = round(rebuilt_values.get(period_key_name, 0), 2)
            source_total += source_value
            rebuilt_total += rebuilt_value
            diff_ratio = abs(rebuilt_value - source_value) / source_value if source_value else (1 if rebuilt_value else 0)
            period_cells.append(
                {
                    "periodKey": period_key_name,
                    "source": round(source_value, 2),
                    "rebuilt": round(rebuilt_value, 2),
                    "diffRatio": round(diff_ratio, 4),
                }
            )
        total_diff = abs(rebuilt_total - source_total) / source_total if source_total else (1 if rebuilt_total else 0)
        rows.append(
            {
                "name": name,
                "cells": period_cells,
                "total": {
                    "source": round(source_total, 2),
                    "rebuilt": round(rebuilt_total, 2),
                    "diffRatio": round(total_diff, 4),
                },
            }
        )
    return rows


def canonicalize_grouped_map(grouped_map, preferred_labels=None):
    preferred_labels = preferred_labels or {}
    merged = defaultdict(lambda: defaultdict(float))
    labels = {}

    for raw_name, values in (grouped_map or {}).items():
        canonical_key = normalize_label(raw_name)
        if not canonical_key:
            canonical_key = str(clean(raw_name) or raw_name or "")
        display_name = preferred_labels.get(canonical_key) or labels.get(canonical_key) or raw_name
        labels[canonical_key] = display_name
        for period_key_name, amount in (values or {}).items():
            merged[display_name][period_key_name] += amount

    return merged


def blocked_labels(rule):
    return {clean(value) for value in rule["hourRules"]["blockedLabels"]}


def detect_person(label_clean, next_label_clean, rule, blocked):
    modes = rule["hourRules"]["personDetection"]
    person = None
    if "ag_code_name" in modes:
        person = collaborator_name(label_clean)
    if person:
        return person

    if "plain_name_before_ano" in modes and isinstance(label_clean, str) and next_label_clean == rule["hourRules"]["yearLabel"]:
        raw = label_clean.strip()
        if raw and raw not in blocked and not raw.startswith(rule["hourRules"]["activityPrefix"]):
            return raw
    return None


def parse_hour_maps(wb, rule):
    hour_rule = rule["hourRules"]
    blocked = blocked_labels(rule)
    start_col = hour_rule["valueStartColumnIndex"]
    end_col = hour_rule["valueEndColumnIndex"]
    row_slice = slice(start_col, end_col)

    person_month_wp_hours = defaultdict(float)
    person_month_wp_money = defaultdict(float)
    person_total_hours = defaultdict(float)
    person_total_money = defaultdict(float)
    person_wp_money = defaultdict(float)
    project_months = set()

    for sheet_name in wb.sheetnames:
        if not sheet_name.startswith(hour_rule["sheetPrefix"]):
            continue
        wp = clean(sheet_name.replace(hour_rule["sheetPrefix"].replace("_WP", "_"), ""))
        ws = wb[sheet_name]
        current_person = None
        current_years = []
        current_months = []
        rows = list(ws.iter_rows(values_only=True))

        for idx, row in enumerate(rows):
            label = row[hour_rule["labelColumnIndex"]]
            label_clean = clean(label)
            next_label = rows[idx + 1][hour_rule["labelColumnIndex"]] if idx + 1 < len(rows) else None
            next_label_clean = clean(next_label)
            person = detect_person(label_clean, next_label_clean, rule, blocked)
            if person:
                current_person = person
                current_years = []
                current_months = []
                continue

            if label_clean == hour_rule["yearLabel"]:
                current_years = []
                active_year = None
                for value in row[row_slice]:
                    if isinstance(value, (int, float)):
                        active_year = int(value)
                    current_years.append(active_year)
                continue

            if is_month_header(label_clean, hour_rule["monthHeaderContains"]):
                current_months = list(row[row_slice])
                continue

            if isinstance(label_clean, str) and hour_rule["eligibleRowContains"] in label_clean.lower() and current_person:
                for idx, value in enumerate(row[row_slice]):
                    amount = num(value)
                    if not amount or idx >= len(current_years) or idx >= len(current_months):
                        continue
                    period = month_label(current_years[idx], current_months[idx])
                    if not period:
                        continue
                    project_months.add(period)
                    person_month_wp_money[(current_person, wp, period)] += amount
                    person_total_money[current_person] += amount
                    person_wp_money[(current_person, wp)] += amount
                continue

            if isinstance(label_clean, str) and label_clean.strip().lower().startswith(hour_rule["activityPrefix"].lower()) and current_person:
                for idx, value in enumerate(row[row_slice]):
                    hours = num(value)
                    if not hours or idx >= len(current_years) or idx >= len(current_months):
                        continue
                    period = month_label(current_years[idx], current_months[idx])
                    if not period:
                        continue
                    project_months.add(period)
                    person_month_wp_hours[(current_person, wp, period)] += hours
                    person_total_hours[current_person] += hours

    return (
        person_month_wp_hours,
        person_month_wp_money,
        person_total_hours,
        person_total_money,
        person_wp_money,
        project_months,
    )


def build_dataset(rule):
    key = rule["key"]
    source = resolve_source_path(rule["source"])
    source_access = workbook_access_path(source)
    wb = openpyxl.load_workbook(source_access, data_only=True, read_only=True)

    invest_sheet_name = find_sheet_name(wb, rule["investmentRules"]["sheetName"])
    if not invest_sheet_name:
        raise ValueError(f"Could not find Investment sheet matching '{rule['investmentRules']['sheetName']}'")
    invest = wb[invest_sheet_name]
    idt_eligible_by_wp, rh_eligible_by_wp, idt_eligible_by_rubrica, idt_rows, all_rows, investment_exclusion_log = build_investment_details(invest, rule)
    approved_by_wp_rubrica = defaultdict(float)
    for row in all_rows:
        approved_by_wp_rubrica[(row["wp"], row["rubrica"])] += row["eligible"]

    (
        person_month_wp_hours,
        person_month_wp_money,
        person_total_hours,
        person_total_money,
        person_wp_money,
        project_months,
    ) = parse_hour_maps(wb, rule)

    movement_paths = build_movement_paths(source, rule)
    pessoal_paths = build_pessoal_paths(source, rule)
    movement_manifest = build_movement_manifest_summary(rule)
    order_map = {}
    pessoal_order_map = {}
    movement_records = []
    pessoal_records = []
    reference_orders = []
    movement_investment_rows = []
    signature_candidates = build_signature_candidates(all_rows)
    order_maps_by_path = {}
    if movement_paths:
        for index, movement_path in enumerate(movement_paths):
            try:
                movement_wb = openpyxl.load_workbook(workbook_access_path(movement_path), data_only=True, read_only=True)
            except (BadZipFile, OSError, PermissionError):
                continue
            reference_ws = movement_wb[
                find_sheet_name(
                    movement_wb,
                    rule["movementRules"].get("referenceSheetName", "ReferÃªncias"),
                )
            ]
            if index == 0:
                reference_orders = parse_reference_orders(reference_ws)
            current_order_map = build_order_map(reference_ws, all_rows, rule)
            order_maps_by_path[str(movement_path)] = current_order_map
            order_map.update(current_order_map)
        movement_records = parse_movement_files(movement_paths, order_maps_by_path, signature_candidates, project_months, rule)
        movement_investment_rows = parse_movement_investment_rows(movement_paths, rule)

    if pessoal_paths:
        for pessoal_path in pessoal_paths:
            try:
                pessoal_wb = openpyxl.load_workbook(workbook_access_path(pessoal_path), data_only=True, read_only=True)
            except (BadZipFile, OSError, PermissionError):
                continue
            pessoal_reference_ws = pessoal_wb[
                find_sheet_name(
                    pessoal_wb,
                    rule["movementRules"].get("referenceSheetName", "ReferÃªncias"),
                )
            ]
            pessoal_order_map.update(build_personnel_order_map(pessoal_reference_ws, all_rows, rule))
        if pessoal_order_map:
            pessoal_records = parse_pessoal_files(pessoal_paths, pessoal_order_map)

    months_sorted = sorted(project_months, key=month_sort_key)
    month_index = {month: idx for idx, month in enumerate(months_sorted)}

    records = []
    for (person, wp, period), hours in sorted(person_month_wp_hours.items()):
        records.append(
            {
                "person": person,
                "wp": wp,
                "month": period,
                "monthIndex": month_index.get(period, 0),
                "hours": round(hours, 2),
                "eligibleExecuted": round(person_month_wp_money.get((person, wp, period), 0), 2),
            }
        )

    executed_by_wp = defaultdict(float)
    for (_, wp), value in person_wp_money.items():
        executed_by_wp[wp] += value

    for record in movement_records:
        record["monthIndex"] = month_index.get(record["month"], 0)

    validation = None
    execution_source_path = None
    execution_rules = rule.get("executionRules")
    if execution_rules and execution_rules.get("source"):
        execution_source = resolve_source_path(execution_rules["source"])
        execution_source_path = str(execution_source)
        periods, rh_source, other_source, source_totals = parse_execution_workbook(execution_source, rule)

        rh_rebuilt = defaultdict(lambda: defaultdict(float))
        periods_have_ranges = all("startKey" in period and "endKey" in period for period in periods)
        if periods_have_ranges:
            for record in records:
                record_month_key = month_key_from_label(record["month"])
                for period in periods:
                    if period["startKey"] <= record_month_key <= period["endKey"]:
                        rh_rebuilt[record["wp"]][period["key"]] += record["eligibleExecuted"]
        else:
            for pessoal_record in pessoal_records:
                period_key_name = pessoal_record.get("pedido")
                wp_name = pessoal_record.get("wp")
                if not period_key_name or not wp_name:
                    continue
                rh_rebuilt[wp_name][period_key_name] += pessoal_record["executed"]

        pessoal_source = defaultdict(lambda: defaultdict(float))
        for pessoal_record in pessoal_records:
            period_key_name = pessoal_record.get("pedido")
            if not period_key_name:
                continue
            pessoal_source[pessoal_record["wp"]][period_key_name] += pessoal_record["executed"]

        other_rebuilt = build_other_rebuilt(movement_records, periods, rule)

        rebuilt_totals = defaultdict(dict)
        for period in periods:
            period_key_name = period["key"]
            rh_total = round(sum(values.get(period_key_name, 0) for values in rh_rebuilt.values()), 2)
            other_total = round(sum(values.get(period_key_name, 0) for values in other_rebuilt.values()), 2)
            rebuilt_totals["Pessoal"][period_key_name] = rh_total
            rebuilt_totals["Other rubricas"][period_key_name] = other_total
            rebuilt_totals["Overall"][period_key_name] = round(rh_total + other_total, 2)

        source_total_rows = {
            "Pessoal": {period["key"]: round(source_totals["rh"].get(period["key"], 0), 2) for period in periods},
            "Other rubricas": {period["key"]: round(source_totals["other"].get(period["key"], 0), 2) for period in periods},
            "Overall": {period["key"]: round(source_totals["overall"].get(period["key"], 0), 2) for period in periods},
        }

        personnel_rubrica = rule["investmentRules"]["personnelRubricaValue"]
        project_rubricas = sorted(
            {
                clean(row.get("rubrica"))
                for row in all_rows
                if clean(row.get("rubrica"))
            }
        )
        preferred_labels = {normalize_label(label): label for label in project_rubricas}
        for label in list(other_source.keys()) + list(other_rebuilt.keys()):
            canonical = normalize_label(label)
            if canonical and canonical not in preferred_labels:
                preferred_labels[canonical] = label
        preferred_labels[normalize_label("Pessoal")] = "Pessoal"
        preferred_labels[normalize_label("Other rubricas")] = "Other rubricas"
        preferred_labels[normalize_label("Overall")] = "Overall"
        pessoal_source = canonicalize_grouped_map(pessoal_source, preferred_labels)
        rh_rebuilt = canonicalize_grouped_map(rh_rebuilt, preferred_labels)
        other_source = canonicalize_grouped_map(other_source, preferred_labels)
        other_rebuilt = canonicalize_grouped_map(other_rebuilt, preferred_labels)
        exec_source_rows = {"Pessoal": source_total_rows["Pessoal"]}
        exec_rebuilt_rows = {"Pessoal": rebuilt_totals["Pessoal"]}
        exec_order = ["Pessoal"]

        for rubrica in project_rubricas:
            if rubrica == personnel_rubrica:
                continue
            exec_source_rows[rubrica] = {period["key"]: round(other_source.get(rubrica, {}).get(period["key"], 0), 2) for period in periods}
            exec_rebuilt_rows[rubrica] = {period["key"]: round(other_rebuilt.get(rubrica, {}).get(period["key"], 0), 2) for period in periods}
            exec_order.append(rubrica)

        exec_source_rows["Overall"] = source_total_rows["Overall"]
        exec_rebuilt_rows["Overall"] = rebuilt_totals["Overall"]
        exec_order.append("Overall")

        validation = {
            "periods": [{"key": period["key"], "label": period["label"]} for period in periods],
            "thresholdWarn": execution_rules.get("thresholdWarn", 0.01),
            "thresholdError": execution_rules.get("thresholdError", 0.02),
            "summaryMatrix": build_validation_matrix(exec_source_rows, exec_rebuilt_rows, periods, exec_order),
            "rhMatrix": build_validation_matrix(rh_source, rh_rebuilt, periods, sorted(rh_source.keys())),
            "pessoalMatrix": build_validation_matrix(pessoal_source, rh_rebuilt, periods, sorted(set(pessoal_source.keys()) | set(rh_rebuilt.keys()))),
            "otherMatrix": build_validation_matrix(
                other_source,
                other_rebuilt,
                periods,
                sorted(set(other_source.keys()) | set(other_rebuilt.keys())),
            ),
        }

    approved_rubrica_rows = []
    for (wp, rubrica), value in sorted(approved_by_wp_rubrica.items()):
        approved_rubrica_rows.append({"wp": wp, "rubrica": rubrica, "approved": round(value, 2)})

    movement_reference_rows = []
    for item in reference_orders:
        order_number = item.get("orderNumber")
        signature = clean(item.get("signature"))
        details = order_map.get(order_number, {})
        label = f"{order_number} / {signature}" if signature else str(order_number)
        movement_reference_rows.append(
            {
                "orderNumber": order_number,
                "label": label,
                "wp": details.get("wp"),
                "rubrica": details.get("rubrica"),
            }
        )

    project_name = clean(wb["Capa"]["C6"].value)
    project_code = wb["Capa"]["C7"].value
    beneficiary = find_beneficiary(wb["Capa"])

    total_eligible = sum(idt_eligible_by_wp.values())
    total_executed = sum(person_total_money.values())
    total_hours = sum(person_total_hours.values())

    return {
        "key": key,
        "project": {
            "name": project_name,
            "beneficiary": beneficiary,
            "code": project_code,
            "source": clean(source.name),
            "sourcePath": str(source),
            "sourceAccessPath": str(source_access),
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
        },
        "kpis": {
            "eligibleTotal": round(total_eligible, 2),
            "executedTotal": round(total_executed, 2),
            "executionRate": round(total_executed / total_eligible, 4) if total_eligible else 0,
            "hoursTotal": round(total_hours, 2),
            "collaboratorsTotal": len(person_total_hours),
        },
        "financial": {
            "idtEligibleByWp": rounded_rows(sorted(idt_eligible_by_wp.items())),
            "rhEligibleByWp": rounded_rows(sorted(rh_eligible_by_wp.items())),
            "idtEligibleByRubrica": rounded_rows(sorted(idt_eligible_by_rubrica.items())),
            "idtInvestmentRows": idt_rows,
            "investmentRows": all_rows,
            "approvedByWpRubrica": approved_rubrica_rows,
            "executedByWpFromHours": rounded_rows(sorted(executed_by_wp.items())),
        },
        "movements": {
            "files": [clean(path.parent.name) for path in movement_paths],
            "manifest": movement_manifest,
            "records": movement_records,
            "orderMap": [{"orderNumber": order_number, **details} for order_number, details in sorted(order_map.items())],
            "referenceRows": movement_reference_rows,
            "pedidoInvestmentRows": movement_investment_rows,
        },
        "pessoal": {
            "files": [clean(path.parent.name) for path in pessoal_paths],
            "records": pessoal_records,
            "orderMap": [{"orderNumber": order_number, **details} for order_number, details in sorted(pessoal_order_map.items())],
        },
        "validation": validation,
        "validationSources": {
            "execucaoPath": execution_source_path,
            "pessoalPath": movement_manifest.get("rootPath") if movement_manifest else str(source.parent),
            "movimentosPath": movement_manifest.get("rootPath") if movement_manifest else str(source.parent),
            "mapaPath": str(source),
        },
        "time": {
            "months": months_sorted,
            "records": records,
        },
        "rules": {
            "eligibleMode": rule["investmentRules"]["eligibleValue"]["mode"],
            "personDetection": rule["hourRules"]["personDetection"],
            "executionComparisonBasis": rule.get("executionRules", {}).get("comparisonBasis", {}).get("mode"),
            "movementAuditValueField": movement_audit_value_field(rule),
            "movementComparisonGroupBy": rule.get("movementRules", {}).get("executionComparison", {}).get("groupBy"),
        },
    }


def load_rules():
    with RULES.open("r", encoding="utf-8-sig") as handle:
        return load(handle)


def main():
    config = load_rules()
    defaults = config.get("defaults", {})
    target_key = sys.argv[1] if len(sys.argv) > 1 else None

    if target_key:
        with OUT.open("r", encoding="utf-8") as handle:
            payload = load(handle)
        rule = next((item for item in config["datasets"] if item["key"] == target_key), None)
        if not rule:
            raise RuntimeError(f"Dataset '{target_key}' not found in workbook rules.")
        payload["datasets"][target_key] = build_dataset(merge_dict(defaults, rule))
    else:
        payload = {
            "defaultKey": config["defaultKey"],
            "datasets": {rule["key"]: build_dataset(merge_dict(defaults, rule)) for rule in config["datasets"]},
        }

    with OUT.open("w", encoding="utf-8") as handle:
        dump(payload, handle, ensure_ascii=False, indent=2)

    with OUT_JS.open("w", encoding="utf-8") as handle:
        handle.write("window.DASHBOARD_DATA = ")
        dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write(";\n")

    print(OUT)


if __name__ == "__main__":
    main()
