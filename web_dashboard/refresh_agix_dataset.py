import json
from pathlib import Path

from extract_dashboard_data import OUT, OUT_JS, RULES, build_dataset, load, merge_dict


def main():
    with RULES.open("r", encoding="utf-8") as handle:
        config = load(handle)
    defaults = config.get("defaults", {})
    agix_rule = next(rule for rule in config["datasets"] if rule["key"] == "agix")
    agix_dataset = build_dataset(merge_dict(defaults, agix_rule))

    with OUT.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    payload["datasets"]["agix"] = agix_dataset

    with OUT.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    with OUT_JS.open("w", encoding="utf-8") as handle:
        handle.write("window.DASHBOARD_DATA = ")
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write(";\n")

    print(str(OUT))


if __name__ == "__main__":
    main()
