import json
import sys
from collections import defaultdict
from pathlib import Path


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: analyze_remaining_diffs.py <dataset_key> <rubrica> [<rubrica>...]")

    dataset_key = sys.argv[1]
    target_rubricas = list(sys.argv[2:])
    payload = json.loads(Path("web_dashboard/dashboard-data.json").read_text(encoding="utf-8"))
    dataset = payload["datasets"][dataset_key]
    validation = dataset.get("validation") or {}
    periods = [period["key"] for period in validation.get("periods") or []]
    summary = {row["name"]: row for row in validation.get("summaryMatrix") or []}
    other = {row["name"]: row for row in validation.get("otherMatrix") or []}
    movement_records = dataset.get("movements", {}).get("records") or []

    for rubrica in target_rubricas:
        print(f"=== {dataset_key} :: {rubrica}")
        row = summary.get(rubrica) or other.get(rubrica)
        if row:
            print("matrix totals:", row.get("total"))
            for cell in row.get("cells", []):
                if cell.get("source") or cell.get("rebuilt"):
                    print(" ", cell["periodKey"], cell["source"], cell["rebuilt"], cell["diffRatio"])
        else:
            print("matrix row missing")

        by_pedido = defaultdict(float)
        by_pedido_order = defaultdict(lambda: defaultdict(float))
        for rec in movement_records:
            if str(rec.get("rubrica")) != rubrica:
                continue
            pedido = rec.get("pedido") or ""
            order_number = rec.get("orderNumber")
            value = float(rec.get("executed") or 0)
            by_pedido[pedido] += value
            by_pedido_order[pedido][order_number] += value

        print("movement support:")
        for period in periods:
            if by_pedido.get(period):
                print(" ", period, round(by_pedido[period], 2), dict(sorted(by_pedido_order[period].items())))
        print()


if __name__ == "__main__":
    main()
