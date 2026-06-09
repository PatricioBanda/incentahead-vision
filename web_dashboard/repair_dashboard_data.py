import json
from pathlib import Path


def main():
    path = Path("web_dashboard/dashboard-data.json")
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    payload, end = decoder.raw_decode(text)
    cleaned = json.dumps(payload, ensure_ascii=False, indent=2)
    path.write_text(cleaned, encoding="utf-8")
    js_path = Path("web_dashboard/dashboard-data.js")
    js_path.write_text("window.DASHBOARD_DATA = " + cleaned + ";\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
