from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from upload_parser import parse_uploaded_workbook_bytes
import extract_dashboard_data as edd
import folder_scanner
import portfolio_scanner
from company_registry import CompanyRegistry

HOST = "127.0.0.1"
PORT = 8876
BASE_DIR = Path(__file__).resolve().parent
INVENTORIES_DIR = BASE_DIR / "inventories"

SCAN_LOCK = threading.Lock()
SCAN_STATE = {"running": False, "family": None, "done": 0, "total": 0, "message": "", "errors": [], "finishedAt": None}


def _run_portfolio_scan(family_ids):
    def progress(family, done, total, message):
        with SCAN_LOCK:
            SCAN_STATE.update({"family": family, "done": done, "total": total, "message": message})

    try:
        portfolio_scanner.scan_families(family_ids, progress_cb=progress)
    except Exception as error:  # pragma: no cover
        with SCAN_LOCK:
            SCAN_STATE["errors"].append(f"{type(error).__name__}: {error}")
    finally:
        with SCAN_LOCK:
            SCAN_STATE["running"] = False
            SCAN_STATE["finishedAt"] = True


class DashboardApiHandler(BaseHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Filename, X-Eligible-Mode")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if self.path == "/api/health":
            self._send_json(200, {"ok": True, "service": "local-dashboard-server"})
            return
        if self.path == "/api/portfolio":
            self._handle_get_portfolio()
            return
        if self.path == "/api/scan-status":
            with SCAN_LOCK:
                self._send_json(200, {"ok": True, **SCAN_STATE})
            return
        if self.path == "/api/registry":
            self._send_json(200, {"ok": True, "companies": CompanyRegistry().companies})
            return
        self._serve_static()

    def do_POST(self):
        if self.path == "/api/import-workbook":
            self._handle_import_workbook()
            return
        if self.path == "/api/list-folders":
            self._handle_list_folders()
            return
        if self.path == "/api/scan-folder":
            self._handle_scan_folder()
            return
        if self.path == "/api/load-inventory":
            self._handle_load_inventory()
            return
        if self.path == "/api/scan-portfolio":
            self._handle_scan_portfolio()
            return
        if self.path == "/api/scan-branch":
            self._handle_scan_branch()
            return
        if self.path == "/api/registry/resolve":
            self._handle_registry_resolve()
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def _handle_get_portfolio(self):
        try:
            portfolio = portfolio_scanner.load_portfolio()
            empty = not portfolio.get("participations")
            self._send_json(200, {"ok": True, "empty": empty, "portfolio": portfolio})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_scan_portfolio(self):
        try:
            body = self._read_json_body()
            families = body.get("families") or "all"
            if families == "all":
                profiles = portfolio_scanner.load_profiles()
                families = [profile["familyId"] for profile in profiles["families"]]
            with SCAN_LOCK:
                if SCAN_STATE["running"]:
                    self._send_json(409, {"ok": False, "error": "A scan is already running."})
                    return
                SCAN_STATE.update({"running": True, "family": None, "done": 0, "total": 0, "message": "starting", "errors": [], "finishedAt": None})
            thread = threading.Thread(target=_run_portfolio_scan, args=(families,), daemon=True)
            thread.start()
            self._send_json(200, {"ok": True, "started": True, "families": families})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_scan_branch(self):
        try:
            body = self._read_json_body()
            family_id = body.get("familyId", "")
            branch = body.get("branch", "")
            if not family_id or not branch:
                self._send_json(400, {"ok": False, "error": "Missing familyId or branch."})
                return
            portfolio = portfolio_scanner.scan_families([family_id], branch_filter=branch)
            self._send_json(200, {"ok": True, "portfolio": portfolio})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_registry_resolve(self):
        try:
            body = self._read_json_body()
            source_id = body.get("sourceId", "")
            target_id = body.get("targetId", "")
            if not source_id or not target_id:
                self._send_json(400, {"ok": False, "error": "Missing sourceId or targetId."})
                return
            registry = CompanyRegistry()
            registry.merge(source_id, target_id)
            registry.save()

            portfolio = portfolio_scanner.load_portfolio()
            for participation in portfolio["participations"].values():
                if participation["companyId"] == source_id:
                    participation["companyId"] = target_id
            portfolio["unresolved"] = [item for item in portfolio.get("unresolved", []) if item.get("companyId") != source_id]
            portfolio_scanner._rebuild_companies(portfolio, registry)
            portfolio_scanner.save_portfolio(portfolio)
            self._send_json(200, {"ok": True})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _read_json_body(self):
        content_length = int(self.headers.get("Content-Length", "0") or 0)
        if content_length <= 0:
            return {}
        raw = self.rfile.read(content_length)
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _handle_import_workbook(self):
        try:
            content_length = int(self.headers.get("Content-Length", "0") or 0)
            if content_length <= 0:
                self._send_json(400, {"ok": False, "error": "Missing workbook body."})
                return

            filename = self.headers.get("X-Filename", "uploaded.xlsx")
            eligible_mode = self.headers.get("X-Eligible-Mode", "prefer_changed_else_original")
            raw_bytes = self.rfile.read(content_length)
            dataset = parse_uploaded_workbook_bytes(raw_bytes, filename, eligible_mode=eligible_mode)
            self._send_json(200, {"ok": True, "dataset": dataset})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_list_folders(self):
        try:
            body = self._read_json_body()
            root_path_text = body.get("rootPath", "")
            if not root_path_text:
                self._send_json(400, {"ok": False, "error": "Missing rootPath."})
                return
            root_path = Path(root_path_text)
            if not root_path.is_dir():
                self._send_json(400, {"ok": False, "error": f"Root folder not found: {root_path}"})
                return

            folders = []
            for child in root_path.iterdir():
                if not child.is_dir():
                    continue
                try:
                    stat = child.stat()
                    modified_at = stat.st_mtime
                except OSError:
                    modified_at = None
                folders.append(
                    {
                        "name": child.name,
                        "fullPath": str(child),
                        "modifiedAt": modified_at,
                    }
                )
            folders.sort(key=lambda item: item["name"].lower())
            self._send_json(200, {"ok": True, "rootPath": str(root_path), "folders": folders})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_scan_folder(self):
        try:
            body = self._read_json_body()
            root_path = body.get("rootPath", "")
            if not root_path:
                self._send_json(400, {"ok": False, "error": "Missing rootPath."})
                return
            beneficiary = body.get("beneficiary") or None

            inventory = folder_scanner.scan_folder(root_path, default_beneficiary=beneficiary)
            rules = edd.load_rules()
            defaults = rules.get("defaults", {})

            companies = []
            built_datasets = {}
            for company in inventory["companies"]:
                result = folder_scanner.attempt_auto_build(company, defaults)
                companies.append(
                    {
                        "beneficiary": company["beneficiary"],
                        "counts": company["counts"],
                        "status": result["status"],
                        "key": result.get("key"),
                        "reason": result.get("reason"),
                        "dataset": result.get("dataset"),
                    }
                )
                if result["status"] == "built":
                    built_datasets[result["key"]] = result["dataset"]

            folder_scanner.save_inventory(inventory, INVENTORIES_DIR)

            if built_datasets:
                self._merge_built_datasets(built_datasets)
                self._link_dataset_to_participation(root_path, next(iter(built_datasets)))

            self._send_json(200, {"ok": True, "inventory": inventory, "companies": companies})
        except NotADirectoryError as error:
            self._send_json(400, {"ok": False, "error": str(error)})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _handle_load_inventory(self):
        try:
            body = self._read_json_body()
            inventory_id = body.get("inventoryId", "")
            if not inventory_id:
                self._send_json(400, {"ok": False, "error": "Missing inventoryId."})
                return
            inventory = folder_scanner.load_inventory(inventory_id, INVENTORIES_DIR)
            self._send_json(200, {"ok": True, "inventory": inventory})
        except FileNotFoundError as error:
            self._send_json(404, {"ok": False, "error": str(error)})
        except Exception as error:  # pragma: no cover
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})

    def _link_dataset_to_participation(self, root_path, dataset_key):
        try:
            portfolio = portfolio_scanner.load_portfolio()
            normalized_root = str(Path(root_path)).lower()
            changed = False
            for participation in portfolio.get("participations", {}).values():
                if str(Path(participation["path"])).lower() == normalized_root:
                    participation["datasetKey"] = dataset_key
                    changed = True
            if changed:
                portfolio_scanner.save_portfolio(portfolio)
        except Exception:  # pragma: no cover - linking is best-effort
            pass

    def _merge_built_datasets(self, built_datasets):
        if edd.OUT.exists():
            with edd.OUT.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        else:
            payload = {"defaultKey": next(iter(built_datasets)), "datasets": {}}

        payload["datasets"].update(built_datasets)

        with edd.OUT.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        edd.OUT_JS.write_text(
            "window.DASHBOARD_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n",
            encoding="utf-8",
        )

    def log_message(self, format, *args):
        return

    def _send_json(self, status_code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self):
        request_path = self.path.split("?", 1)[0]
        relative = request_path.lstrip("/") or "index.html"
        candidate = (BASE_DIR / relative).resolve()
        if BASE_DIR not in candidate.parents and candidate != BASE_DIR:
            self._send_json(403, {"ok": False, "error": "Forbidden"})
            return
        if not candidate.exists() or not candidate.is_file():
            self._send_json(404, {"ok": False, "error": "Not found"})
            return

        content = candidate.read_bytes()
        content_type, _ = mimetypes.guess_type(str(candidate))
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def main():
    server = ThreadingHTTPServer((HOST, PORT), DashboardApiHandler)
    print(f"Serving dashboard API on http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local dashboard API.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
