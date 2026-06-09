from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


AGIX_ROOT = Path(
    r"C:\Users\Lenovo\OneDrive - INCENTAHEAD CONSULTING, UNIPESSOAL LDA"
    r"\INCENTAHEAD - Documentos 1\4.Projetos\4.3.Execução\2. PRR"
    r"\Agendas Mobilizadoras\INOV.AM\5. Execução"
    r"\5.3 Pedidos de Pagamento Intercalares\03_Agix"
)

OUTPUT_PATH = Path(r"C:\Users\Lenovo\Documents\Incentahead vision\web_dashboard\agix_file_map.json")

PATTERNS = (
    "fpp_idt_pessoal*.xlsx",
    "fpp_movimentos*.xlsx",
    "*Listagem Comprovantes*.xlsx",
)


@dataclass
class FileEntry:
    name: str
    full_path: str
    size_bytes: int
    last_modified: str


def collect_pattern_files(folder: Path, pattern: str) -> list[FileEntry]:
    entries: list[FileEntry] = []
    for file_path in sorted(folder.glob(pattern), key=lambda path: path.name.lower()):
        try:
            stat = file_path.stat()
        except OSError:
            continue
        entries.append(
            FileEntry(
                name=file_path.name,
                full_path=str(file_path),
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            )
        )
    return entries


def natural_key(value: str) -> list[object]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", value)]


def collect_root_workbooks(root: Path) -> list[FileEntry]:
    entries: list[FileEntry] = []
    for file_path in sorted(root.iterdir(), key=lambda path: path.name.lower()):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in {".xlsx", ".xlsm", ".xlsb", ".xls"}:
            continue
        try:
            stat = file_path.stat()
        except OSError:
            continue
        entries.append(
            FileEntry(
                name=file_path.name,
                full_path=str(file_path),
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            )
        )
    return entries


def pedido_number(folder_name: str) -> int | None:
    match = re.search(r"PTRI nº(\d+)", folder_name, re.IGNORECASE)
    return int(match.group(1)) if match else None


def build_folder_record(folder: Path) -> dict[str, object]:
    pattern_matches = {pattern: collect_pattern_files(folder, pattern) for pattern in PATTERNS}
    movement_candidates = [asdict(entry) for entry in pattern_matches["fpp_movimentos*.xlsx"]]
    movement_candidates.sort(key=lambda item: natural_key(str(item["name"])))
    selected_movement = movement_candidates[-1] if movement_candidates else None

    tracked_files: list[dict[str, object]] = []
    for pattern, matches in pattern_matches.items():
        for match in matches:
            record = asdict(match)
            record["match_pattern"] = pattern
            tracked_files.append(record)
    tracked_files.sort(key=lambda item: natural_key(str(item["name"])))

    return {
        "folder_name": folder.name,
        "folder_path": str(folder),
        "pedido_number": pedido_number(folder.name),
        "rh_workbook": asdict(pattern_matches["fpp_idt_pessoal*.xlsx"][0]) if pattern_matches["fpp_idt_pessoal*.xlsx"] else None,
        "movement_workbook": selected_movement,
        "movement_candidates": movement_candidates,
        "comprovantes_workbook": asdict(pattern_matches["*Listagem Comprovantes*.xlsx"][0]) if pattern_matches["*Listagem Comprovantes*.xlsx"] else None,
        "files": tracked_files,
    }


def build_manifest(root: Path) -> dict[str, object]:
    root_workbooks = [asdict(entry) for entry in collect_root_workbooks(root)]
    pedido_folders = sorted((folder for folder in root.iterdir() if folder.is_dir()), key=lambda path: natural_key(path.name))
    pedido_records = [build_folder_record(folder) for folder in pedido_folders]

    return {
        "root_path": str(root),
        "root_workbooks": root_workbooks,
        "pedido_folders": pedido_records,
    }


def main() -> None:
    manifest = build_manifest(AGIX_ROOT)
    OUTPUT_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
