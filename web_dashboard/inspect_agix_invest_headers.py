import openpyxl

from extract_dashboard_data import clean, load_rules, merge_dict, normalize_label, resolve_source_path, workbook_access_path


def main():
    config = load_rules()
    defaults = config.get("defaults", {})
    agix_rule = next(rule for rule in config["datasets"] if rule["key"] == "agix")
    rule = merge_dict(defaults, agix_rule)
    source = resolve_source_path(rule["source"])
    wb = openpyxl.load_workbook(workbook_access_path(source), data_only=True, read_only=True)
    ws = wb[rule["investmentRules"]["sheetName"]]
    for row_num in range(1, 16):
        values = [clean(value) for value in next(ws.iter_rows(min_row=row_num, max_row=row_num, values_only=True))]
        labels = [normalize_label(value) for value in values]
        print(row_num, labels)


if __name__ == "__main__":
    main()
