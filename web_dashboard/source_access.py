from json import load
from pathlib import Path
import hashlib
import json
import shutil
import unicodedata
from zipfile import BadZipFile

import openpyxl

BASE_DIR = Path(__file__).resolve().parent
SOURCE_CACHE_DIR = BASE_DIR / "_source_cache"
MANIFEST_CACHE = {}


def resolve_source_path(path_text):
    path = Path(path_text)
    if path.is_absolute():
        return path
    return (BASE_DIR / path).resolve()


def cache_paths_for_source(source_path):
    digest = hashlib.md5(str(source_path).encode("utf-8")).hexdigest()[:12]
    cache_file = SOURCE_CACHE_DIR / f"{digest}_{source_path.name}"
    meta_file = SOURCE_CACHE_DIR / f"{digest}_{source_path.stem}.json"
    return cache_file, meta_file


def _normalize_cache_name(value):
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.casefold()


def find_cached_source(source_path):
    direct_cache, _ = cache_paths_for_source(source_path)
    if direct_cache.exists():
        return direct_cache
    if not SOURCE_CACHE_DIR.exists():
        return None
    target_name = _normalize_cache_name(source_path.name)
    matches = sorted(
        (
            item
            for item in SOURCE_CACHE_DIR.glob("*.xlsx")
            if _normalize_cache_name(item.name).endswith(target_name)
        ),
        key=lambda item: item.stat().st_mtime_ns if item.exists() else 0,
        reverse=True,
    )
    return matches[0] if matches else None


def refresh_workbook_cache(source_path):
    SOURCE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file, meta_file = cache_paths_for_source(source_path)

    source_stat = source_path.stat()
    source_meta = {
        "source_path": str(source_path),
        "size": source_stat.st_size,
        "mtime_ns": source_stat.st_mtime_ns,
    }

    if cache_file.exists() and meta_file.exists():
        try:
            cached_meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cached_meta = None
        if cached_meta == source_meta:
            return cache_file, meta_file

    shutil.copy2(source_path, cache_file)
    meta_file.write_text(json.dumps(source_meta, indent=2), encoding="utf-8")
    return cache_file, meta_file


def workbook_access_path(path_text):
    source_path = resolve_source_path(path_text)

    try:
        cache_file, _ = refresh_workbook_cache(source_path)
        return cache_file
    except OSError:
        cache_file = find_cached_source(source_path)
        if cache_file:
            return cache_file
        return source_path


def open_workbook(path_text, **kwargs):
    source_path = resolve_source_path(path_text)
    try:
        workbook = openpyxl.load_workbook(source_path, **kwargs)
    except (BadZipFile, OSError, PermissionError):
        fallback_path = workbook_access_path(source_path)
        if Path(fallback_path) == source_path:
            raise
        return openpyxl.load_workbook(fallback_path, **kwargs)
    else:
        try:
            refresh_workbook_cache(source_path)
        except OSError:
            pass
        return workbook


def load_manifest(path_text):
    path = resolve_source_path(path_text)
    cache_key = str(path)
    if cache_key not in MANIFEST_CACHE:
        with path.open("r", encoding="utf-8") as handle:
            MANIFEST_CACHE[cache_key] = load(handle)
    return MANIFEST_CACHE[cache_key]
