"""Structure-only portfolio scanner.

Walks the execution tree using family profiles (family_profiles.json) and
produces a portfolio inventory keyed by canonical company. OneDrive-safe by
construction: this module never opens file contents — directory names and
os.scandir metadata only (no open(), no zipfile, no openpyxl).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from company_registry import CompanyRegistry
from folder_scanner import (
    WORKBOOK_EXTENSIONS,
    classify_file,
    normalize_text,
    parse_payment_request_key,
    slugify,
)

BASE_DIR = Path(__file__).resolve().parent
PROFILES_PATH = BASE_DIR / "family_profiles.json"
PORTFOLIO_DIR = BASE_DIR / "portfolio"
PORTFOLIO_PATH = PORTFOLIO_DIR / "portfolio_inventory.json"

PEDIDO_DATE_PATTERN = re.compile(r"\(([a-z]{3})[-./]?\s*(\d{4})\)")
PT_MONTHS = {
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}
MAX_PEDIDO_DEPTH = 3
STAGE_ORDER = ["candidatura", "decisao", "execucao", "encerramento"]


def load_profiles() -> dict:
    return json.loads(PROFILES_PATH.read_text(encoding="utf-8"))


def _compile(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(pattern) for pattern in patterns or []]


def _matches_any(name: str, compiled: list[re.Pattern]) -> bool:
    normalized = normalize_text(name)
    return any(pattern.search(normalized) for pattern in compiled)


def _scan_entries(path: str):
    """Return (dirs, files) as lists of os.DirEntry. Never raises."""
    dirs, files = [], []
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        dirs.append(entry)
                    else:
                        files.append(entry)
                except OSError:
                    continue
    except OSError:
        pass
    return dirs, files


def _find_child_dir(path: str, hint: str) -> str | None:
    dirs, _ = _scan_entries(path)
    for entry in dirs:
        if hint in normalize_text(entry.name):
            return entry.path
    return None


def _entry_meta(entry) -> dict:
    try:
        stat = entry.stat(follow_symlinks=False)
        return {"sizeBytes": stat.st_size, "modifiedAt": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()}
    except OSError:
        return {"sizeBytes": None, "modifiedAt": None}


def _source_from_file(entry, base_path: Path) -> dict | None:
    name = entry.name
    if name.startswith("~$"):
        return None
    suffix = Path(name).suffix.lower()
    if suffix not in WORKBOOK_EXTENSIONS:
        return None
    classification = classify_file(Path(entry.path), base_path)
    return {
        "sourceType": classification["detectedSourceType"],
        "confidenceLabel": classification["confidenceLabel"],
        "name": name,
        "path": entry.path,
        **_entry_meta(entry),
    }


def _count_file(entry, counts: dict):
    name = normalize_text(entry.name)
    suffix = Path(entry.name).suffix.lower()
    if suffix == ".pdf":
        if "comprovante" in name:
            counts["comprovantesPdf"] = counts.get("comprovantesPdf", 0) + 1
        elif "extrato" in name:
            counts["extratosPdf"] = counts.get("extratosPdf", 0) + 1
        else:
            counts["otherPdf"] = counts.get("otherPdf", 0) + 1
    else:
        counts["otherFiles"] = counts.get("otherFiles", 0) + 1


def _walk_sources(root: str, base_path: Path, skip: list[re.Pattern], max_depth: int) -> tuple[list[dict], dict, bool]:
    """Collect workbook sources + bulk counts below root. Returns (sources, counts, has_amostra)."""
    sources: list[dict] = []
    counts: dict = {}
    has_amostra = False
    stack = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        dirs, files = _scan_entries(current)
        for entry in files:
            source = _source_from_file(entry, base_path)
            if source:
                sources.append(source)
            else:
                _count_file(entry, counts)
        if depth >= max_depth:
            continue
        for entry in dirs:
            if "amostra" in normalize_text(entry.name):
                has_amostra = True
            if _matches_any(entry.name, skip):
                continue
            if "documentos rh" in normalize_text(entry.name):
                inner_dirs, _ = _scan_entries(entry.path)
                counts["employeeFolders"] = counts.get("employeeFolders", 0) + len(inner_dirs)
                continue
            stack.append((entry.path, depth + 1))
    return sources, counts, has_amostra


def _pedido_from_folder(entry, base_path: Path, skip: list[re.Pattern]) -> dict | None:
    key = parse_payment_request_key(entry.name)
    if not key:
        return None
    period = None
    date_match = PEDIDO_DATE_PATTERN.search(normalize_text(entry.name))
    if date_match and date_match.group(1) in PT_MONTHS:
        period = f"{date_match.group(2)}-{PT_MONTHS[date_match.group(1)]:02d}"
    sources, counts, has_amostra = _walk_sources(entry.path, base_path, skip, MAX_PEDIDO_DEPTH)
    return {
        "pedidoKey": key,
        "label": entry.name,
        "path": entry.path,
        "period": period,
        "sources": sources,
        "counts": counts,
        "hasAmostra": has_amostra,
    }


def _detect_phases(dir_names: list[str], phase_patterns: dict[str, re.Pattern]) -> list[str]:
    present = []
    for phase, pattern in phase_patterns.items():
        if any(pattern.search(normalize_text(name)) for name in dir_names):
            present.append(phase)
    return present


def _stage_from_phases(phases: list[str]) -> str:
    stage = "unknown"
    ranked = {"candidatura": 0, "decisao": 1, "pedidos_pagamento": 2, "execucao": 2, "encerramento": 3}
    best = -1
    for phase in phases:
        rank = ranked.get(phase, -1)
        if rank > best:
            best = rank
            stage = {0: "candidatura", 1: "decisao", 2: "execucao", 3: "encerramento"}[rank]
    return stage


def _pedido_completeness(pedido: dict, expected: list[str]) -> dict:
    present = {source["sourceType"] for source in pedido["sources"]}
    if pedido["counts"].get("comprovantesPdf"):
        present.add("COMPROVANTES")
    if pedido["counts"].get("extratosPdf"):
        present.add("EXTRATOS")
    if pedido.get("hasAmostra"):
        present.add("AMOSTRA")
    missing = [item for item in expected if item not in present]
    score = 1.0 if not expected else round((len(expected) - len(missing)) / len(expected), 2)
    return {"expected": expected, "missing": missing, "score": score}


def _participation_completeness(participation: dict, profile: dict) -> dict:
    expected_company = profile.get("expectedCompanySources", [])
    present = {source["sourceType"] for source in participation["companySources"]}
    missing = [item for item in expected_company if item not in present]
    company_score = 1.0 if not expected_company else (len(expected_company) - len(missing)) / len(expected_company)
    pedido_scores = [pedido["completeness"]["score"] for pedido in participation["pedidos"]]
    scores = [company_score]
    if pedido_scores:
        scores.append(sum(pedido_scores) / len(pedido_scores))
    return {
        "score": round(sum(scores) / len(scores), 2),
        "missingCompanySources": missing,
        "pedidoCount": len(participation["pedidos"]),
    }


def _scan_pedidos_container(container_path: str, base_path: Path, profile: dict, skip: list[re.Pattern]):
    """Return (pedidos, partners, extra_company_sources) found inside a pedidos folder."""
    pedidos, partners, extra_sources = [], [], []
    dirs, files = _scan_entries(container_path)
    for entry in files:
        source = _source_from_file(entry, base_path)
        if source:
            extra_sources.append(source)
    for entry in dirs:
        if _matches_any(entry.name, skip):
            continue
        pedido = _pedido_from_folder(entry, base_path, skip)
        if pedido:
            pedidos.append(pedido)
            continue
        if profile.get("allowPartnerLevel"):
            partner_pedidos = []
            partner_sources = []
            inner_dirs, inner_files = _scan_entries(entry.path)
            for inner in inner_files:
                source = _source_from_file(inner, base_path)
                if source:
                    partner_sources.append(source)
            for inner in inner_dirs:
                pedido = _pedido_from_folder(inner, base_path, skip)
                if pedido:
                    partner_pedidos.append(pedido)
            if partner_pedidos or partner_sources:
                partners.append({"name": entry.name, "sources": partner_sources, "pedidos": partner_pedidos})
    return pedidos, partners, extra_sources


def _build_participation(profile, registry, company_entry, level_label, base_path, skip, phase_patterns):
    company_id = registry.register(company_entry.name)
    fuzzy = registry.fuzzy_candidates(company_entry.name)
    dirs, files = _scan_entries(company_entry.path)
    dir_names = [entry.name for entry in dirs]
    phases = _detect_phases(dir_names, phase_patterns)

    company_sources = []
    for entry in files:
        source = _source_from_file(entry, base_path)
        if source:
            company_sources.append(source)

    pedidos, partners = [], []
    if profile["structure"] == "agenda_consortium":
        for entry in dirs:
            if _matches_any(entry.name, skip):
                continue
            pedido = _pedido_from_folder(entry, base_path, skip)
            if pedido:
                pedidos.append(pedido)
            elif "documentos" in normalize_text(entry.name):
                nested_sources, _, _ = _walk_sources(entry.path, base_path, skip, 2)
                company_sources.extend(nested_sources)
    else:
        container = None
        for hint in profile.get("pedidosSubpathHints", []):
            container = _find_child_dir(company_entry.path, hint)
            if container:
                break
        if not container and profile.get("flatExecutionAllowed"):
            container = _find_child_dir(company_entry.path, "execucao") or _find_child_dir(company_entry.path, "execu")
        if container:
            pedidos, partners, extra_sources = _scan_pedidos_container(container, base_path, profile, skip)
            company_sources.extend(extra_sources)

    expected_pedido = profile.get("expectedPedidoSources", [])
    for pedido in pedidos:
        pedido["completeness"] = _pedido_completeness(pedido, expected_pedido)
    for partner in partners:
        for pedido in partner["pedidos"]:
            pedido["completeness"] = _pedido_completeness(pedido, expected_pedido)

    def pedido_rank(item):
        if item["pedidoKey"] == "PTRF":
            return (1, 0)
        digits = re.sub(r"\D", "", item["pedidoKey"])
        return (0, int(digits) if digits else 0)

    pedidos.sort(key=pedido_rank)

    participation = {
        "participationId": f"{profile['familyId']}::{slugify(level_label)}::{slugify(company_entry.name)}",
        "companyId": company_id,
        "companyFolder": company_entry.name,
        "familyId": profile["familyId"],
        "program": profile.get("program", ""),
        "line": profile.get("line", ""),
        "branch": level_label,
        "path": company_entry.path,
        "stage": "execucao" if profile["structure"] == "agenda_consortium" else _stage_from_phases(phases),
        "phasesPresent": phases,
        "partners": partners,
        "companySources": company_sources,
        "pedidos": pedidos,
        "buildSupport": None,
        "datasetKey": None,
        "fuzzyCandidates": fuzzy,
    }
    build_support = profile.get("buildSupport")
    if build_support and (not build_support.get("branches") or level_label in build_support.get("branches", [])):
        participation["buildSupport"] = build_support.get("builder")
    participation["completeness"] = _participation_completeness(participation, profile)
    return participation


def _looks_like_company_dir(path: str, phase_patterns: dict[str, re.Pattern]) -> bool:
    dirs, _ = _scan_entries(path)
    names = [entry.name for entry in dirs]
    return len(_detect_phases(names, phase_patterns)) >= 2


def scan_family(profile: dict, registry: CompanyRegistry, profiles: dict, progress_cb=None, branch_filter: str | None = None):
    root = Path(profiles["rootPath"]).joinpath(*profile["rootSubpath"])
    skip = _compile(profiles.get("skipFolderPatterns", []))
    phase_patterns = {key: re.compile(value) for key, value in profiles.get("phaseFolderPatterns", {}).items()}
    exclude_levels = [normalize_text(item) for item in profile.get("excludeLevelFolders", [])]

    participations = []
    errors = []
    started = time.time()

    if profile["structure"] == "pessoal_hub":
        hub = {}
        dirs, _ = _scan_entries(str(root))
        for entry in dirs:
            if _matches_any(entry.name, skip):
                continue
            company_id = registry.register(entry.name)
            sources, _, _ = _walk_sources(entry.path, root, skip, 1)
            pessoal_sources = [source for source in sources if source["sourceType"] in ("PESSOAL", "OTHER")]
            if pessoal_sources:
                hub[company_id] = {"path": entry.path, "sources": pessoal_sources}
        return {"participations": [], "pessoalHub": hub, "errors": errors, "durationSec": round(time.time() - started, 1)}

    level_dirs, _ = _scan_entries(str(root))
    level_dirs = [
        entry
        for entry in level_dirs
        if not _matches_any(entry.name, skip) and normalize_text(entry.name) not in exclude_levels
    ]
    if branch_filter:
        level_dirs = [entry for entry in level_dirs if entry.name == branch_filter or entry.path == branch_filter]
    total = len(level_dirs)

    for index, level_entry in enumerate(level_dirs):
        if progress_cb:
            progress_cb(profile["familyId"], index, total, level_entry.name)
        try:
            if profile["structure"] == "agenda_consortium":
                companies_path = level_entry.path
                for hint in profile.get("companySubpathHints", []):
                    next_path = _find_child_dir(companies_path, hint)
                    if next_path:
                        companies_path = next_path
                if companies_path == level_entry.path:
                    continue
                company_dirs, _ = _scan_entries(companies_path)
                for company_entry in company_dirs:
                    if _matches_any(company_entry.name, skip):
                        continue
                    participations.append(
                        _build_participation(profile, registry, company_entry, level_entry.name, root, skip, phase_patterns)
                    )
            else:
                company_dirs, _ = _scan_entries(level_entry.path)
                company_dirs = [entry for entry in company_dirs if not _matches_any(entry.name, skip)]
                names = [entry.name for entry in company_dirs]
                if len(_detect_phases(names, phase_patterns)) >= 2:
                    participations.append(
                        _build_participation(profile, registry, level_entry, level_entry.name, root, skip, phase_patterns)
                    )
                    continue
                for company_entry in company_dirs:
                    if not _looks_like_company_dir(company_entry.path, phase_patterns):
                        continue
                    participations.append(
                        _build_participation(profile, registry, company_entry, level_entry.name, root, skip, phase_patterns)
                    )
        except Exception as error:  # pragma: no cover - resilience per branch
            errors.append(f"{level_entry.name}: {type(error).__name__}: {error}")

    if progress_cb:
        progress_cb(profile["familyId"], total, total, "done")
    return {"participations": participations, "pessoalHub": None, "errors": errors, "durationSec": round(time.time() - started, 1)}


def load_portfolio() -> dict:
    if PORTFOLIO_PATH.is_file():
        return json.loads(PORTFOLIO_PATH.read_text(encoding="utf-8"))
    return {"schemaVersion": 1, "rootPath": "", "scan": {}, "companies": {}, "participations": {}, "pessoalHub": {}, "unresolved": []}


def save_portfolio(portfolio: dict):
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    PORTFOLIO_PATH.write_text(json.dumps(portfolio, ensure_ascii=False, indent=1), encoding="utf-8")


def _rebuild_companies(portfolio: dict, registry: CompanyRegistry):
    companies: dict[str, dict] = {}
    for participation in portfolio["participations"].values():
        company_id = participation["companyId"]
        record = registry.companies.get(company_id, {})
        company = companies.setdefault(
            company_id,
            {
                "companyId": company_id,
                "displayName": record.get("displayName", company_id),
                "aliases": record.get("aliases", []),
                "status": record.get("status", "auto"),
                "pessoalHub": portfolio.get("pessoalHub", {}).get(company_id),
                "participationIds": [],
            },
        )
        company["participationIds"].append(participation["participationId"])
    for company_id, hub in (portfolio.get("pessoalHub") or {}).items():
        if company_id not in companies:
            record = registry.companies.get(company_id, {})
            companies[company_id] = {
                "companyId": company_id,
                "displayName": record.get("displayName", company_id),
                "aliases": record.get("aliases", []),
                "status": record.get("status", "auto"),
                "pessoalHub": hub,
                "participationIds": [],
            }
        else:
            companies[company_id]["pessoalHub"] = hub
    portfolio["companies"] = companies


def merge_family_result(portfolio: dict, profile: dict, result: dict, registry: CompanyRegistry, profiles: dict, branch_filter: str | None = None):
    family_id = profile["familyId"]
    portfolio["rootPath"] = profiles["rootPath"]
    if result.get("pessoalHub") is not None:
        portfolio["pessoalHub"] = result["pessoalHub"]
    else:
        prefix = f"{family_id}::"
        if branch_filter:
            prefix = f"{family_id}::{slugify(branch_filter)}::"
        previous = portfolio["participations"]
        portfolio["participations"] = {
            key: value for key, value in previous.items() if not key.startswith(prefix)
        }
        unresolved = [item for item in portfolio.get("unresolved", []) if item.get("familyId") != family_id]
        for participation in result["participations"]:
            # Rescans must not lose links created by dashboard builds.
            existing = previous.get(participation["participationId"])
            if existing and existing.get("datasetKey"):
                participation["datasetKey"] = existing["datasetKey"]
            portfolio["participations"][participation["participationId"]] = participation
            if participation.pop("fuzzyCandidates", None):
                unresolved.append(
                    {
                        "folderName": participation["companyFolder"],
                        "path": participation["path"],
                        "familyId": family_id,
                        "companyId": participation["companyId"],
                        "candidates": registry.fuzzy_candidates(participation["companyFolder"]),
                    }
                )
        portfolio["unresolved"] = unresolved
    portfolio["scan"][family_id] = {
        "scannedAt": datetime.now(timezone.utc).isoformat(),
        "durationSec": result["durationSec"],
        "errors": result["errors"],
        "participationCount": len(result.get("participations", [])),
    }
    _rebuild_companies(portfolio, registry)


def scan_families(family_ids: list[str], progress_cb=None, branch_filter: str | None = None, persist: bool = True) -> dict:
    profiles = load_profiles()
    registry = CompanyRegistry()
    portfolio = load_portfolio()
    by_id = {profile["familyId"]: profile for profile in profiles["families"]}
    for family_id in family_ids:
        profile = by_id.get(family_id)
        if not profile:
            continue
        result = scan_family(profile, registry, profiles, progress_cb=progress_cb, branch_filter=branch_filter)
        merge_family_result(portfolio, profile, result, registry, profiles, branch_filter=branch_filter)
        if persist:
            registry.save()
            save_portfolio(portfolio)
    return portfolio


def main():
    parser = argparse.ArgumentParser(description="Structure-only portfolio scanner")
    parser.add_argument("--family", action="append", help="family id (repeatable); default: all")
    parser.add_argument("--branch", help="only scan this level-1 branch (folder name or full path)")
    parser.add_argument("--dry-run", action="store_true", help="do not persist results")
    args = parser.parse_args()

    profiles = load_profiles()
    family_ids = args.family or [profile["familyId"] for profile in profiles["families"]]

    def progress(family, done, total, message):
        print(f"[{family}] {done}/{total} {message}")

    portfolio = scan_families(family_ids, progress_cb=progress, branch_filter=args.branch, persist=not args.dry_run)

    for family_id in family_ids:
        meta = portfolio["scan"].get(family_id, {})
        print(f"\n== {family_id}: {meta.get('participationCount', 0)} participations in {meta.get('durationSec')}s; errors: {len(meta.get('errors', []))}")
        for error in meta.get("errors", [])[:5]:
            print("   !", error)
    print(f"\nCompanies: {len(portfolio['companies'])} · Participations: {len(portfolio['participations'])} · Unresolved: {len(portfolio['unresolved'])}")
    if not args.dry_run:
        print(f"Saved to {PORTFOLIO_PATH}")


if __name__ == "__main__":
    main()
