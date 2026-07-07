from collections import defaultdict


def build_other_rebuilt(movement_records, periods, rule, *, clean_value, parse_payment_request_key_fn):
    grouping = rule.get("movementRules", {}).get("executionComparison", {}).get("groupBy", "rubrica")
    rebuilt = defaultdict(lambda: defaultdict(float))
    for movement in movement_records:
        period_key_name = parse_payment_request_key_fn(movement.get("sourceFile"))
        if not period_key_name:
            continue
        if grouping == "wp":
            group_key = clean_value(movement.get("wp") or "")
        else:
            group_key = clean_value(movement.get("rubrica") or "")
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


def canonicalize_grouped_map(grouped_map, preferred_labels=None, *, normalize_label_fn, clean_value):
    preferred_labels = preferred_labels or {}
    merged = defaultdict(lambda: defaultdict(float))
    labels = {}

    for raw_name, values in (grouped_map or {}).items():
        canonical_key = normalize_label_fn(raw_name)
        if not canonical_key:
            canonical_key = str(clean_value(raw_name) or raw_name or "")
        display_name = preferred_labels.get(canonical_key) or labels.get(canonical_key) or raw_name
        labels[canonical_key] = display_name
        for period_key_name, amount in (values or {}).items():
            merged[display_name][period_key_name] += amount

    return merged


def build_validation_payload(
    *,
    periods,
    records,
    pessoal_records,
    movement_records,
    all_rows,
    rule,
    rh_source,
    other_source,
    source_totals,
    clean_value,
    normalize_label_fn,
    month_key_from_label_fn,
    parse_payment_request_key_fn,
):
    rh_rebuilt = defaultdict(lambda: defaultdict(float))
    periods_have_ranges = all("startKey" in period and "endKey" in period for period in periods)
    if periods_have_ranges:
        for record in records:
            record_month_key = month_key_from_label_fn(record["month"])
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

    other_rebuilt = build_other_rebuilt(
        movement_records,
        periods,
        rule,
        clean_value=clean_value,
        parse_payment_request_key_fn=parse_payment_request_key_fn,
    )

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
    project_rubricas = sorted({clean_value(row.get("rubrica")) for row in all_rows if clean_value(row.get("rubrica"))})
    preferred_labels = {normalize_label_fn(label): label for label in project_rubricas}
    for label in list(other_source.keys()) + list(other_rebuilt.keys()):
        canonical = normalize_label_fn(label)
        if canonical and canonical not in preferred_labels:
            preferred_labels[canonical] = label
    preferred_labels[normalize_label_fn("Pessoal")] = "Pessoal"
    preferred_labels[normalize_label_fn("Other rubricas")] = "Other rubricas"
    preferred_labels[normalize_label_fn("Overall")] = "Overall"

    pessoal_source = canonicalize_grouped_map(
        pessoal_source, preferred_labels, normalize_label_fn=normalize_label_fn, clean_value=clean_value
    )
    rh_rebuilt = canonicalize_grouped_map(
        rh_rebuilt, preferred_labels, normalize_label_fn=normalize_label_fn, clean_value=clean_value
    )
    other_source = canonicalize_grouped_map(
        other_source, preferred_labels, normalize_label_fn=normalize_label_fn, clean_value=clean_value
    )
    other_rebuilt = canonicalize_grouped_map(
        other_rebuilt, preferred_labels, normalize_label_fn=normalize_label_fn, clean_value=clean_value
    )

    exec_source_rows = {"Pessoal": source_total_rows["Pessoal"]}
    exec_rebuilt_rows = {"Pessoal": rebuilt_totals["Pessoal"]}
    exec_order = ["Pessoal"]

    for rubrica in project_rubricas:
        if rubrica == personnel_rubrica:
            continue
        exec_source_rows[rubrica] = {
            period["key"]: round(other_source.get(rubrica, {}).get(period["key"], 0), 2) for period in periods
        }
        exec_rebuilt_rows[rubrica] = {
            period["key"]: round(other_rebuilt.get(rubrica, {}).get(period["key"], 0), 2) for period in periods
        }
        exec_order.append(rubrica)

    exec_source_rows["Overall"] = source_total_rows["Overall"]
    exec_rebuilt_rows["Overall"] = rebuilt_totals["Overall"]
    exec_order.append("Overall")

    return {
        "periods": [{"key": period["key"], "label": period["label"]} for period in periods],
        "thresholdWarn": rule.get("executionRules", {}).get("thresholdWarn", 0.01),
        "thresholdError": rule.get("executionRules", {}).get("thresholdError", 0.02),
        "summaryMatrix": build_validation_matrix(exec_source_rows, exec_rebuilt_rows, periods, exec_order),
        "rhMatrix": build_validation_matrix(rh_source, rh_rebuilt, periods, sorted(rh_source.keys())),
        "pessoalMatrix": build_validation_matrix(
            pessoal_source, rh_rebuilt, periods, sorted(set(pessoal_source.keys()) | set(rh_rebuilt.keys()))
        ),
        "otherMatrix": build_validation_matrix(
            other_source, other_rebuilt, periods, sorted(set(other_source.keys()) | set(other_rebuilt.keys()))
        ),
    }
