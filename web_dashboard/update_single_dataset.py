import json
from pathlib import Path

from extract_dashboard_data import load_rules, merge_dict, build_dataset, OUT, OUT_JS


def main(target_key: str = "amcubed"):
    config = load_rules()
    defaults = config.get("defaults", {})

    with OUT.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    rule = next((item for item in config["datasets"] if item["key"] == target_key), None)
    if not rule:
        raise RuntimeError(f"Dataset {target_key} not found in workbook rules.")

    payload["datasets"][target_key] = build_dataset(merge_dict(defaults, rule))

    with OUT.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    with OUT_JS.open("w", encoding="utf-8") as handle:
        handle.write("window.DASHBOARD_DATA = ")
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write(";\n")

    print(f"Updated dataset: {target_key}")


if __name__ == "__main__":
    main()
