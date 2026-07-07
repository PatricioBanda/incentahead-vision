from __future__ import annotations

import json
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zipfile import BadZipFile

import extract_dashboard_data as edd

WORKBOOK_EXTENSIONS = {".xlsx", ".xlsm", ".xlsb", ".xls"}

SOURCE_TYPES = (
    "MAPA",
    "EXECUCAO",
    "PESSOAL",
    "MOVIMENTOS",
    "COMPROVANTES",
    "EXTRATOS",
    "SUBSIDIOS",
    "AMOSTRA",
    "DOCUMENTOS_BASE",
    "CANDIDATURA_INVESTIMENTO",
    "OTHER",
)

# Seeded from the proven patterns already used in map_agix_files.py / scan_inovam_companies.py,
# extended to cover the remaining PRD §8.2 categories.
CLASSIFICATION_RULES = [
    {
        "sourceType": "MAPA",
        "namePatterns": ["mapa imput", "mapa de imput", "mapa_imput", "mapa de investimentos", "mapa investimento"],
        "directoryPatterns": [],
        "confidence": 0.9,
        "priority": 10,
    },
    {
        "sourceType": "EXECUCAO",
        "namePatterns": ["execu", "ptri n", "ptr n"],
        "directoryPatterns": [],
        "confidence": 0.85,
        "priority": 10,
    },
    {
        "sourceType": "PESSOAL",
        "namePatterns": [
            "fpp_idt_pessoal",
            "fpp idt pessoal",
            "mapa horas",
            "imputacao horas",
            "imputação horas",
            "imputacao total",
            "imputacaorh",
            "imputacao rh",
            "disponibilidade rh",
            "listagem pessoal",
            "afetacao historica",
            "registo horas",
            "pessoal inov",
            "rh inov",
        ],
        "directoryPatterns": ["mapas da consola", "documentos base", "registo horas", "documentos rh"],
        "confidence": 0.85,
        "priority": 20,
    },
    {
        "sourceType": "MOVIMENTOS",
        "namePatterns": ["fpp_movimentos", "fpp movimentos"],
        "directoryPatterns": [],
        "confidence": 0.85,
        "priority": 20,
    },
    {
        "sourceType": "COMPROVANTES",
        "namePatterns": ["listagem comprovantes", "comprovantes", "evidencias", "evidências"],
        "directoryPatterns": [],
        "confidence": 0.8,
        "priority": 20,
    },
    {
        "sourceType": "EXTRATOS",
        "namePatterns": ["extratos contabilisticos", "extratos contabilísticos", "extrato contabilistico", "extratos"],
        "directoryPatterns": ["extratos", "centros custo", "centro custo"],
        "confidence": 0.75,
        "priority": 25,
    },
    {
        "sourceType": "SUBSIDIOS",
        "namePatterns": ["mapa subsidios", "sub ferias"],
        "directoryPatterns": ["subsidios", "recibos aumentos"],
        "confidence": 0.75,
        "priority": 25,
    },
    {
        "sourceType": "AMOSTRA",
        "namePatterns": [],
        "directoryPatterns": ["amostra"],
        "confidence": 0.6,
        "priority": 35,
    },
    {
        "sourceType": "DOCUMENTOS_BASE",
        "namePatterns": [],
        "directoryPatterns": ["documentos base", "documentos internos"],
        "confidence": 0.6,
        "priority": 30,
    },
    {
        "sourceType": "CANDIDATURA_INVESTIMENTO",
        "namePatterns": ["candidatura", "investimento", "cronograma", "milestones", "orcamento", "orçamento"],
        "directoryPatterns": ["candidatura"],
        "confidence": 0.6,
        "priority": 30,
    },
]

PEDIDO_PATTERN = re.compile(r"(?:PTRI|PTR|PP)\s*(?:n[ºo]\s*)?(\d+)", re.IGNORECASE)
PTRF_PATTERN = re.compile(r"\bPTRF\b", re.IGNORECASE)
LEADING_NUMBER_PATTERN = re.compile(r"^\s*(\d+)\s*[-._]?\s*")


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().strip()


def slugify(value: str) -> str:
    text = normalize_text(value)
    text = LEADING_NUMBER_PATTERN.sub("", text)
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or "company"


def parse_payment_request_key(value: str) -> str | None:
    text = str(value or "")
    match = PEDIDO_PATTERN.search(text)
    if match:
        return f"PP{int(match.group(1))}"
    if PTRF_PATTERN.search(text):
        return "PTRF"
    return None


def extract_path_context(file_path: Path, root_path: Path) -> dict:
    try:
        relative_parts = file_path.relative_to(root_path).parts
    except ValueError:
        relative_parts = file_path.parts

    beneficiary = relative_parts[0] if relative_parts else None
    payment_request = None
    for part in relative_parts:
        key = parse_payment_request_key(part)
        if key:
            payment_request = key
            break

    return {"beneficiary": beneficiary, "paymentRequest": payment_request}


def classify_file(file_path: Path, root_path: Path, rules=CLASSIFICATION_RULES) -> dict:
    name = normalize_text(file_path.name)
    directory = normalize_text(str(file_path.parent))

    best = None
    for rule in sorted(rules, key=lambda item: item["priority"]):
        name_hit = any(pattern in name for pattern in rule["namePatterns"])
        dir_hit = any(pattern in directory for pattern in rule["directoryPatterns"])
        if not name_hit and not dir_hit:
            continue

        if name_hit and dir_hit:
            label = "High"
            score = rule["confidence"]
        elif name_hit:
            label = "Medium"
            score = rule["confidence"] * 0.85
        else:
            label = "Low"
            score = rule["confidence"] * 0.6

        reasons = []
        if name_hit:
            reasons.append(f"matched file name pattern for {rule['sourceType']}")
        if dir_hit:
            reasons.append(f"matched folder pattern for {rule['sourceType']}")

        candidate = {
            "detectedSourceType": rule["sourceType"],
            "confidenceScore": round(score, 2),
            "confidenceLabel": label,
            "classificationReasons": reasons,
        }
        if best is None or candidate["confidenceScore"] > best["confidenceScore"]:
            best = candidate

    if best is None:
        return {
            "detectedSourceType": "OTHER",
            "confidenceScore": 0.0,
            "confidenceLabel": "Manual Review",
            "classificationReasons": ["no classification rule matched"],
        }
    return best


def rank_candidates(files: list[dict]) -> list[dict]:
    def rank(entry):
        name = Path(entry["fullPath"]).stem.lower()
        clean_bonus = 0 if any(token in name for token in ("anotado", "amostra")) else 1
        version_match = re.search(r"_v(\d+)$", name)
        version = int(version_match.group(1)) if version_match else 0
        depth = -len(Path(entry["directory"]).parts)
        return (entry["confidenceScore"], clean_bonus, version, depth)

    return sorted(files, key=rank, reverse=True)


def _file_entry(file_path: Path, root_path: Path, file_id: int) -> dict:
    try:
        stat = file_path.stat()
        size_bytes = stat.st_size
        created_at = datetime.fromtimestamp(stat.st_ctime, tz=timezone.utc).isoformat()
        modified_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    except OSError:
        size_bytes, created_at, modified_at = 0, None, None

    classification = classify_file(file_path, root_path)
    context = extract_path_context(file_path, root_path)

    return {
        "fileId": f"f{file_id}",
        "fullPath": str(file_path),
        "name": file_path.name,
        "extension": file_path.suffix.lower(),
        "directory": str(file_path.parent),
        "sizeBytes": size_bytes,
        "createdAt": created_at,
        "modifiedAt": modified_at,
        "agenda": None,
        "project": None,
        "beneficiary": context["beneficiary"],
        "paymentRequest": context["paymentRequest"],
        **classification,
    }


def scan_folder(root_path_text: str, default_beneficiary: str | None = None) -> dict:
    root_path = Path(root_path_text)
    if not root_path.is_dir():
        raise NotADirectoryError(f"Root folder not found: {root_path_text}")

    files = []
    file_id = 0
    for candidate in root_path.rglob("*"):
        if not candidate.is_file() or candidate.suffix.lower() not in WORKBOOK_EXTENSIONS:
            continue
        if candidate.name.startswith("~$"):
            continue
        file_id += 1
        files.append(_file_entry(candidate, root_path, file_id))

    companies: dict[str, dict] = {}
    for entry in files:
        # When root_path is a single company folder (Level 5 selection), every file lives
        # under it directly, so the relative-path beneficiary guess would pick a subfolder
        # name instead of the company name — the caller passes the known company label instead.
        beneficiary = default_beneficiary or entry["beneficiary"] or "Unknown"
        company = companies.setdefault(
            beneficiary,
            {"beneficiary": beneficiary, "filesByType": {source_type: [] for source_type in SOURCE_TYPES}},
        )
        company["filesByType"][entry["detectedSourceType"]].append(entry)

    company_list = []
    for company in companies.values():
        candidates = {
            source_type: rank_candidates(entries)
            for source_type, entries in company["filesByType"].items()
            if entries
        }
        counts = {source_type: len(entries) for source_type, entries in company["filesByType"].items() if entries}
        company_list.append(
            {
                "beneficiary": company["beneficiary"],
                "counts": counts,
                "candidates": candidates,
            }
        )
    company_list.sort(key=lambda item: item["beneficiary"])

    return {
        "inventoryId": uuid.uuid4().hex,
        "rootPath": str(root_path),
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "companies": company_list,
    }


def execution_rule_for(exec_source: str) -> dict:
    return {
        "source": exec_source,
        "sheetName": "Execução",
        "headerRow": 6,
        "subheaderRow": 7,
        "dataStartRow": 8,
        "thresholdWarn": 0.01,
        "thresholdError": 0.02,
    }


def attempt_auto_build(company: dict, defaults: dict) -> dict:
    mapa_candidates = company["candidates"].get("MAPA") or []
    execucao_candidates = company["candidates"].get("EXECUCAO") or []

    if not mapa_candidates or not execucao_candidates:
        return {"status": "needs_review", "reason": "Mapa or Execução file not detected with enough confidence."}

    mapa_path = mapa_candidates[0]["fullPath"]
    execucao_path = execucao_candidates[0]["fullPath"]
    key = slugify(company["beneficiary"])

    rule = edd.merge_dict(
        defaults,
        {
            "key": key,
            "source": mapa_path,
            "executionRules": execution_rule_for(execucao_path),
            "movementRules": {"enabled": True},
        },
    )

    try:
        dataset = edd.build_dataset(rule)
    except (ValueError, BadZipFile, OSError, PermissionError, KeyError) as error:
        return {"status": "failed", "reason": f"{type(error).__name__}: {error}"}

    return {"status": "built", "key": key, "dataset": dataset}


def save_inventory(inventory: dict, inventories_dir: Path) -> Path:
    inventories_dir.mkdir(parents=True, exist_ok=True)
    out_path = inventories_dir / f"{inventory['inventoryId']}.json"
    out_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def load_inventory(inventory_id: str, inventories_dir: Path) -> dict:
    path = inventories_dir / f"{inventory_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Inventory not found: {inventory_id}")
    return json.loads(path.read_text(encoding="utf-8"))
