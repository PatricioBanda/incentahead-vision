import json
from pathlib import Path


KEYS = [
    "agix",
    "amcubed",
    "dream_for_it",
    "hlink",
    "hrv",
    "moldetipo",
    "mvc",
    "placido_roque",
    "pronum",
    "ptscience",
    "setwin",
    "takenet",
    "vidrimolde",
    "void",
    "wiseware",
]


def main():
    data = json.loads(Path("web_dashboard/dashboard-data.json").read_text(encoding="utf-8"))
    for key in KEYS:
        dataset = data["datasets"][key]
        validation = dataset.get("validation") or {}
        periods = validation.get("periods") or []
        summary = validation.get("summaryMatrix") or []
        rh = validation.get("rhMatrix") or []
        pessoal = validation.get("pessoalMatrix") or []
        other = validation.get("otherMatrix") or []

        overall = next(
            (row for row in summary if (row.get("name") or "").strip().lower() == "overall"),
            None,
        )
        total_diff = None if not overall else overall.get("total", {}).get("diffRatio")
        pessoal_zero = None
        if pessoal:
            total = pessoal[0].get("total", {})
            pessoal_zero = total.get("source", 0) == 0 and total.get("rebuilt", 0) > 0

        nonrh_rows = [
            row for row in other if (row.get("name") or "").strip().lower() != "overall"
        ]
        nonrh_nonzero = sum(
            1
            for row in nonrh_rows
            if abs((row.get("total") or {}).get("rebuilt", 0) or 0) > 0
            or abs((row.get("total") or {}).get("source", 0) or 0) > 0
        )

        status = "OK"
        reasons = []
        if not periods:
            status = "FAIL"
            reasons.append("no periods")
        if not summary:
            status = "FAIL"
            reasons.append("no summary matrix")
        if not rh:
            status = "FAIL"
            reasons.append("no RH matrix")
        if pessoal_zero:
            reasons.append("pessoal source zero")
        if total_diff is not None and total_diff > 0.05:
            reasons.append(f"overall diff {total_diff:.1%}")
        elif total_diff is not None and total_diff > 0.01:
            reasons.append(f"overall diff {total_diff:.1%}")
        if nonrh_nonzero == 0:
            reasons.append("no non-RH totals")
        if status != "FAIL" and reasons:
            status = "CHECK"

        diff_text = "n/a" if total_diff is None else f"{total_diff:.1%}"
        reasons_text = ", ".join(reasons) if reasons else "-"
        print(
            f"{key}|{status}|periods={len(periods)}|overall_diff={diff_text}|"
            f"pessoal_zero={pessoal_zero}|nonrh_rows={nonrh_nonzero}|reasons={reasons_text}"
        )


if __name__ == "__main__":
    main()
