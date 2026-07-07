from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from folder_scanner import LEADING_NUMBER_PATTERN, normalize_text

BASE_DIR = Path(__file__).resolve().parent
REGISTRY_PATH = BASE_DIR / "company_registry.json"
INOVAM_MAP_PATH = BASE_DIR / "inovam_company_map.json"

LEGAL_SUFFIX_TOKENS = {"lda", "ldª", "limitada", "sa", "s", "a", "unipessoal", "sociedade", "anonima"}


def canonical_slug(name: str) -> str:
    text = normalize_text(name)
    text = LEADING_NUMBER_PATTERN.sub("", text)
    text = re.sub(r"[,.]", " ", text)
    tokens = text.split()
    while tokens and tokens[-1] in LEGAL_SUFFIX_TOKENS:
        tokens.pop()
    slug = re.sub(r"[^a-z0-9]+", "_", " ".join(tokens)).strip("_")
    return slug


class CompanyRegistry:
    def __init__(self, path: Path = REGISTRY_PATH):
        self.path = path
        self.companies: dict[str, dict] = {}
        self._load()

    def _load(self):
        if self.path.is_file():
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            self.companies = payload.get("companies", {})
        else:
            self._seed_from_inovam_map()
            self.save()

    def _seed_from_inovam_map(self):
        if not INOVAM_MAP_PATH.is_file():
            return
        try:
            payload = json.loads(INOVAM_MAP_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        for company in payload.get("companies", []):
            folder = company.get("company_folder") or ""
            if not folder:
                continue
            self.register(folder, status="confirmed")

    def save(self):
        payload = {
            "schemaVersion": 1,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "companies": self.companies,
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _display_name(self, folder_name: str) -> str:
        return LEADING_NUMBER_PATTERN.sub("", str(folder_name)).strip() or str(folder_name)

    def resolve(self, folder_name: str) -> str | None:
        slug = canonical_slug(folder_name)
        if not slug:
            return None
        if slug in self.companies:
            return slug
        for company_id, record in self.companies.items():
            if slug in record.get("aliasSlugs", []):
                return company_id
        return None

    def fuzzy_candidates(self, folder_name: str) -> list[str]:
        slug = canonical_slug(folder_name)
        if not slug or len(slug) < 4:
            return []
        candidates = []
        for company_id in self.companies:
            if company_id == slug:
                continue
            if company_id.startswith(slug) or slug.startswith(company_id):
                candidates.append(company_id)
        return candidates

    def register(self, folder_name: str, status: str = "auto") -> str:
        """Resolve folder_name to an existing company or create a new entry.

        Exact slug matches merge (folder name added as alias); fuzzy prefix
        collisions still create a separate entry — callers surface
        fuzzy_candidates() for manual review instead of silently merging.
        """
        slug = canonical_slug(folder_name)
        if not slug:
            slug = "unknown"
        existing = self.resolve(folder_name)
        if existing:
            record = self.companies[existing]
            if folder_name not in record["aliases"]:
                record["aliases"].append(folder_name)
                record.setdefault("aliasSlugs", [])
                if slug != existing and slug not in record["aliasSlugs"]:
                    record["aliasSlugs"].append(slug)
            return existing
        self.companies[slug] = {
            "displayName": self._display_name(folder_name),
            "aliases": [folder_name],
            "aliasSlugs": [],
            "status": status,
        }
        return slug

    def merge(self, source_id: str, target_id: str):
        if source_id == target_id or source_id not in self.companies or target_id not in self.companies:
            return
        source = self.companies.pop(source_id)
        target = self.companies[target_id]
        for alias in source.get("aliases", []):
            if alias not in target["aliases"]:
                target["aliases"].append(alias)
        target.setdefault("aliasSlugs", [])
        for alias_slug in [source_id, *source.get("aliasSlugs", [])]:
            if alias_slug != target_id and alias_slug not in target["aliasSlugs"]:
                target["aliasSlugs"].append(alias_slug)
