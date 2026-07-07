from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(
    r"C:\Users\Lenovo\OneDrive - INCENTAHEAD CONSULTING, UNIPESSOAL LDA\INCENTAHEAD - Documentos 1\4.Projetos\4.3.Execução\2. PRR\Agendas Mobilizadoras\INOV.AM\5. Execução\5.3 Pedidos de Pagamento Intercalares"
)
OUT_JSON = Path(__file__).resolve().parent / "inovam_company_map.json"
OUT_MD = Path(__file__).resolve().parent / "inovam_company_map.md"


def sheet_names_from_xlsx(path: Path) -> list[str]:
    try:
        with ZipFile(path, "r") as zf:
            xml = zf.read("xl/workbook.xml").decode("utf-8", errors="ignore")
    except Exception:
        return []
    return re.findall(r'<sheet[^>]+name="([^"]+)"', xml)


def rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except Exception:
        return str(path)


def pedido_key_from_name(name: str) -> str | None:
    match = re.search(r"PTRI\s*n[ºo]?\s*(\d+)", name, re.IGNORECASE)
    if match:
        return f"PP{int(match.group(1))}"
    match = re.match(r"(\d+)\.", name)
    if match:
        return f"PP{int(match.group(1))}"
    return None


def classify_exec_structure(sheet_names: list[str]) -> str:
    normalized = {s.strip().lower() for s in sheet_names}
    if any("execu" in s for s in normalized):
        return "agix_like_execucao_sheet"
    if any("investimentos executados" in s for s in normalized):
        return "executed_investments_sheet"
    return "unknown"


def summarize_company(company_dir: Path) -> dict:
    root_files = list(company_dir.glob("*.xlsx"))
    # More robust file matching
    mapa = next((p for p in root_files if any(k in p.name.lower() for k in ["mapa imput", "mapa de imput", "mapa_imput"]) and "~$" not in p.name), None)
    exec_file = next((p for p in root_files if any(k in p.name.lower() for k in ["execu", "exec_"]) and "~$" not in p.name), None)

    pedido_dirs = sorted([p for p in company_dir.iterdir() if p.is_dir() and pedido_key_from_name(p.name)])
    pessoal_files = sorted(company_dir.rglob("fpp_idt_pessoal*.xlsx"))
    movement_files = sorted(company_dir.rglob("fpp_movimentos*.xlsx"))

    exec_sheets = sheet_names_from_xlsx(exec_file) if exec_file else []
    mapa_sheets = sheet_names_from_xlsx(mapa) if mapa else []

    movement_name_counter = Counter(p.name.lower() for p in movement_files)
    pessoal_name_counter = Counter(p.name.lower() for p in pessoal_files)

    pedido_presence = {}
    for pedido_dir in pedido_dirs:
        key = pedido_key_from_name(pedido_dir.name)
        if not key:
            continue
        pf = list(pedido_dir.rglob("fpp_idt_pessoal*.xlsx"))
        mf = list(pedido_dir.rglob("fpp_movimentos*.xlsx"))
        pedido_presence[key] = {
            "folder": pedido_dir.name,
            "has_pessoal": len(pf) > 0,
            "has_movements": len(mf) > 0,
            "movement_count": len(mf),
            "top_level_pessoal": [p.name for p in pedido_dir.glob("fpp_idt_pessoal*.xlsx")],
            "top_level_movements": [p.name for p in pedido_dir.glob("fpp_movimentos*.xlsx")],
        }

    family = {
        "exec_structure": classify_exec_structure(exec_sheets),
        "has_mapa": mapa is not None,
        "has_execucao": exec_file is not None,
        "has_pessoal": bool(pessoal_files),
        "has_movimentos": bool(movement_files),
        "wp_sheets_count": len([s for s in mapa_sheets if "Mapa de horas_WP" in s]),
        "top_level_pedido_files": all(
            info["top_level_pessoal"] or info["top_level_movements"] for info in pedido_presence.values()
        ),
    }

    return {
        "company_folder": company_dir.name,
        "mapa_file": rel(company_dir, mapa) if mapa else None,
        "exec_file": rel(company_dir, exec_file) if exec_file else None,
        "mapa_sheets": mapa_sheets,
        "exec_sheets": exec_sheets,
        "pedido_count": len(pedido_dirs),
        "pedido_keys": list(pedido_presence.keys()),
        "pedido_presence": pedido_presence,
        "pessoal_file_count": len(pessoal_files),
        "movement_file_count": len(movement_files),
        "pessoal_name_patterns": dict(pessoal_name_counter),
        "movement_name_patterns": dict(movement_name_counter),
        "sample_pessoal_files": [rel(company_dir, p) for p in pessoal_files[:10]],
        "sample_movement_files": [rel(company_dir, p) for p in movement_files[:10]],
        "family": family,
    }


def group_signature(summary: dict) -> str:
    family = summary["family"]
    return " | ".join(
        [
            family["exec_structure"],
            f"pedidos={summary['pedido_count']}",
            f"pessoal={summary['pessoal_file_count']>0}",
            f"mov={summary['movement_file_count']>0}",
            f"top={family['top_level_pedido_files']}",
        ]
    )


def build_markdown(companies: list[dict], groups: dict[str, list[str]]) -> str:
    lines = ["# INOV.AM Company Source Map", ""]
    lines.append("## Structure Groups")
    lines.append("")
    for signature, names in sorted(groups.items()):
        lines.append(f"- `{signature}`")
        lines.append(f"  - {', '.join(names)}")
    lines.append("")
    lines.append("## Companies")
    lines.append("")
    for item in companies:
        lines.append(f"### {item['company_folder']}")
        lines.append(f"- `mapa`: {item['mapa_file'] or 'missing'}")
        lines.append(f"- `execução`: {item['exec_file'] or 'missing'}")
        lines.append(f"- `exec sheets`: {', '.join(item['exec_sheets']) if item['exec_sheets'] else 'none'}")
        lines.append(f"- `pedidos`: {item['pedido_count']} ({', '.join(item['pedido_keys'])})")
        lines.append(f"- `pessoal files`: {item['pessoal_file_count']}")
        lines.append(f"- `movement files`: {item['movement_file_count']}")
        lines.append(f"- `group`: `{group_signature(item)}`")
        lines.append("")
    return "\n".join(lines)


def main():
    company_dirs = sorted(
        [
            p
            for p in ROOT.iterdir()
            if p.is_dir() and re.match(r"^\d+_", p.name)
        ],
        key=lambda p: p.name.lower(),
    )

    companies = [summarize_company(company_dir) for company_dir in company_dirs]
    groups = defaultdict(list)
    for item in companies:
        groups[group_signature(item)].append(item["company_folder"])

    payload = {
        "root": str(ROOT),
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "company_count": len(companies),
        "groups": groups,
        "companies": companies,
    }

    with OUT_JSON.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    OUT_MD.write_text(build_markdown(companies, groups), encoding="utf-8")
    print(OUT_JSON)


if __name__ == "__main__":
    main()
