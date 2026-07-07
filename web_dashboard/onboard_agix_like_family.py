from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from extract_dashboard_data import (
    OUT,
    OUT_JS,
    build_dataset,
    load_rules,
    merge_dict,
)


BASE_DIR = Path(__file__).resolve().parent
STATUS_JSON = BASE_DIR / "inovam_validation_status.json"
STATUS_JS = BASE_DIR / "inovam_validation_status.js"
MAP_JSON = BASE_DIR / "inovam_company_map.json"
REPORT_JSON = BASE_DIR / "agix_like_onboarding_report.json"


def write_json(path: Path, payload: dict):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_status_js(path: Path, payload: dict):
    path.write_text(
        "window.INOVAM_VALIDATION_STATUS = "
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + ";\n",
        encoding="utf-8",
    )


def normalize_token(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " ")
    text = re.sub(r"^\d+[_\s.-]*", "", text)
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text


def execution_rule_for(exec_source: str, overrides: dict | None = None) -> dict:
    base = {
        "source": exec_source,
        "sheetName": "Execução",
        "headerRow": 6,
        "subheaderRow": 7,
        "dataStartRow": 8,
        "column_mapping": {
            "wp": "WP",
            "atividade": "Atividade",
            "rubrica": "Rubrica",
            "eligible": "Valor Elegível"
        },
        "comparisonBasis": {
            "mode": "columns_between_custos_indiretos_and_taxa_apoio",
        },
        "thresholdWarn": 0.01,
        "thresholdError": 0.02,
    }
    if overrides:
        base = merge_dict(base, overrides)
    return base


def main():
    rules = load_rules()
    defaults = rules.get("defaults", {})
    status = json.loads(STATUS_JSON.read_text(encoding="utf-8"))
    company_map = json.loads(MAP_JSON.read_text(encoding="utf-8"))
    payload = json.loads(OUT.read_text(encoding="utf-8"))

    company_root = Path(r"C:\Users\Lenovo\OneDrive - INCENTAHEAD CONSULTING, UNIPESSOAL LDA\INCENTAHEAD - Documentos 1\4.Projetos\4.3.Execução\2. PRR\Agendas Mobilizadoras\INOV.AM\5. Execução\5.3 Pedidos de Pagamento Intercalares")
    company_by_key = {
        normalize_token(item["company_folder"]): item for item in company_map["companies"]
    }

    # Dynamically identify all companies classified as 'agix_like_execucao_sheet' by the scanner
    target_keys = [
        normalize_token(c["company_folder"]) 
        for c in company_map["companies"] 
        if c["family"]["exec_structure"] == "agix_like_execucao_sheet" and normalize_token(c["company_folder"]) != "agix"
    ]

    updated_rules = []
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "targets": target_keys,
        "total_found": len(company_map["companies"]),
        "success": [],
        "skipped": [],
        "failed": [],
    }
    
    # Map existing rules for bootstrapping or updating
    existing_rules_map = {r["key"]: r for r in rules["datasets"]}
    processed_keys = set()

    for key in target_keys:
        processed_keys.add(key)
        company_info = company_by_key.get(key)
        
        if not company_info:
            report["skipped"].append({"key": key, "reason": "not found in company map"})
            continue

        company_folder = company_info.get("company_folder")
        
        # Bootstrap new rule if it doesn't exist, otherwise update existing
        if key in existing_rules_map:
            rule = deepcopy(existing_rules_map[key])
            # Ensure critical investment rules are preserved or defaulted
            if "investmentRules" not in rule:
                rule["investmentRules"] = {"eligibleValue": {"mode": "prefer_changed_else_original"}}
        else:
            rule = {
                "key": key,
                "investmentRules": {"eligibleValue": {"mode": "prefer_changed_else_original"}}
            }

        if not company_info.get("mapa_file") or not company_info.get("exec_file"):
            report["failed"].append(
                {
                    "key": key,
                    "company_folder": company_folder,
                    "reason": "missing mapa/exec file mapping",
                }
            )
            updated_rules.append(rule)
            continue

        company_dir = company_root / company_info["company_folder"]
        rule["source"] = str(company_dir / company_info["mapa_file"])
        
        # Apply execution overrides if they exist in the individual rule
        exec_overrides = rule.get("executionOverrides")
        rule["executionRules"] = execution_rule_for(
            str(company_dir / company_info["exec_file"]),
            overrides=exec_overrides
        )
        
        movement_rules = deepcopy(rule.get("movementRules", {}))
        movement_rules["enabled"] = True
        rule["movementRules"] = movement_rules
        updated_rules.append(rule)

        try:
            dataset = build_dataset(merge_dict(defaults, rule))
            payload["datasets"][key] = dataset
            report["success"].append(
                {
                    "key": key,
                    "company_folder": company_folder,
                    "periods": [
                        period["key"]
                        for period in (dataset.get("validation", {}) or {}).get(
                            "periods", []
                        )
                    ],
                    "movement_files": len(dataset.get("movements", {}).get("files", [])),
                    "pessoal_files": len(dataset.get("pessoal", {}).get("files", [])),
                }
            )
        except Exception as exc:  # noqa: BLE001
            report["failed"].append(
                {
                    "key": key,
                    "company_folder": company_folder,
                    "reason": str(exc),
                }
            )

    # Preserve rules not in target_keys (like amcubed or manual entries)
    final_rules = [r for r in rules["datasets"] if r["key"] not in target_keys] + updated_rules
    rules["datasets"] = final_rules

    successful_keys = {item["key"] for item in report["success"]}
    validated = list(dict.fromkeys(status.get("validated_keys", []) + sorted(successful_keys)))
    status["validated_keys"] = validated
    status["generated_at"] = datetime.now().isoformat(timespec="seconds")

    write_json(BASE_DIR / "workbook-rules.json", rules)
    write_json(OUT, payload)
    OUT_JS.write_text(
        "window.DASHBOARD_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
    write_json(STATUS_JSON, status)
    write_status_js(STATUS_JS, status)
    write_json(REPORT_JSON, report)

    print(REPORT_JSON)


if __name__ == "__main__":
    main()
