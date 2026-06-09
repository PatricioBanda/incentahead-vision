import openpyxl

from extract_dashboard_data import clean, load_rules, merge_dict, resolve_source_path, workbook_access_path, build_movement_paths


def main():
    config = load_rules()
    defaults = config.get("defaults", {})
    agix_rule = next(rule for rule in config["datasets"] if rule["key"] == "agix")
    rule = merge_dict(defaults, agix_rule)
    source = resolve_source_path(rule["source"])
    movement_paths = build_movement_paths(source, rule)
    first = movement_paths[0]
    wb = openpyxl.load_workbook(workbook_access_path(first), data_only=True, read_only=True)
    ws = wb[rule["movementRules"].get("sheetName", "Mapa")]
    for row_num in range(1, 6):
        values = [clean(value) for value in next(ws.iter_rows(min_row=row_num, max_row=row_num, values_only=True))]
        print(row_num, list(enumerate(values[:30])))


if __name__ == "__main__":
    main()
