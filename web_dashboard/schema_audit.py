def init_audit(dataset_key, source_path=None):
    return {
        "datasetKey": dataset_key,
        "sourcePath": source_path,
        "errors": [],
        "warnings": [],
        "checks": [],
    }


def add_issue(audit, level, code, message, **extra):
    entry = {"code": code, "message": message}
    if extra:
        entry.update(extra)
    bucket = "errors" if level == "error" else "warnings"
    audit[bucket].append(entry)
    return entry


def add_check(audit, code, status, message, **extra):
    entry = {"code": code, "status": status, "message": message}
    if extra:
        entry.update(extra)
    audit["checks"].append(entry)
    return entry


def match_sheet_name(wb, preferred_name, clean_value):
    if preferred_name in wb.sheetnames:
        return preferred_name
    preferred_clean = str(clean_value(preferred_name or "")).strip().lower()
    for name in wb.sheetnames:
        if str(clean_value(name)).strip().lower() == preferred_clean:
            return name
    for name in wb.sheetnames:
        cleaned = str(clean_value(name)).strip().lower()
        if preferred_clean and preferred_clean in cleaned:
            return name
    return None


def require_sheet_name(wb, preferred_name, clean_value):
    name = match_sheet_name(wb, preferred_name, clean_value)
    if name:
        return name
    raise KeyError(f"Missing sheet {preferred_name}.")


def audit_hour_map_coverage(wb, rule, all_rows, audit, *, clean_value):
    personnel_rubrica = rule["investmentRules"]["personnelRubricaValue"]
    expected_wps = sorted({row.get("wp") for row in all_rows if clean_value(row.get("rubrica")) == personnel_rubrica and row.get("wp")})
    sheet_prefix = rule["hourRules"]["sheetPrefix"]
    available = set()
    for sheet_name in wb.sheetnames:
        if not sheet_name.startswith(sheet_prefix):
            continue
        wp = clean_value(sheet_name.replace(sheet_prefix.replace("_WP", "_"), ""))
        if wp:
            available.add(wp)
    missing = [wp for wp in expected_wps if wp not in available]
    if missing:
        add_issue(
            audit,
            "error",
            "missing_hour_map_sheets",
            f"Missing hour-map sheets for {', '.join(missing)}.",
            expectedWps=expected_wps,
            availableWps=sorted(available),
            missingWps=missing,
        )
    else:
        add_check(
            audit,
            "hour_map_coverage",
            "ok",
            "Hour-map sheets cover all RH WPs.",
            expectedWps=expected_wps,
            availableWps=sorted(available),
        )


def audit_file_group(audit, code, label, paths, *, level_if_empty="warning"):
    count = len(paths or [])
    if count:
        add_check(audit, code, "ok", f"{label} files found: {count}.", count=count)
    else:
        add_issue(audit, level_if_empty, f"missing_{code}", f"No {label} files found.", count=0)
