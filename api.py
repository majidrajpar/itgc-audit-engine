"""FastAPI backend for the ITGC Audit Engine web interface."""

from datetime import datetime
import io
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Dict, List

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

from config import CANONICAL_SCHEMAS, ITGCConfig
from controls import run_all_controls
from excel_report import generate_excel_report
from ipe import load_and_validate_tables

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
RUNS_DIR = BASE_DIR / "output" / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)

RUN_ID_RE = re.compile(r"^[a-f0-9]{10}$")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB per file


def _prune_old_runs(max_runs: int = 10, max_age_hours: int = 24) -> None:
    """Remove expired or excess run folders so uploaded data and workpapers do not accumulate."""
    now = time.time()
    cutoff = now - (max_age_hours * 3600)
    run_dirs = sorted(
        [p for p in RUNS_DIR.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for idx, rdir in enumerate(run_dirs):
        if idx >= max_runs or rdir.stat().st_mtime < cutoff:
            shutil.rmtree(rdir, ignore_errors=True)

app = FastAPI(title="ITGC Audit Engine")

INPUT_SECTIONS = [
    {
        "id": "apd",
        "title": "Access to Programs & Data",
        "subtitle": "Provisioning, terminations, dormant accounts, UAR, privileged access, and SoD.",
        "inputs": [
            {
                "key": "iam_users",
                "label": "IAM Users",
                "controls": ["APD-01", "APD-02", "APD-03", "APD-04"],
                "description": "Active and disabled user directory export with roles, departments, and account types.",
            },
            {
                "key": "access_tickets",
                "label": "Access Tickets",
                "controls": ["APD-01"],
                "description": "ITSM access approval requests with approver and approval timestamp.",
            },
            {
                "key": "hr_terminations",
                "label": "HR Terminations",
                "controls": ["APD-02"],
                "description": "HR leaver file with hire date, termination date, and garden-leave flag.",
            },
            {
                "key": "auth_logs",
                "label": "Auth Logs",
                "controls": ["APD-02", "APD-03", "APD-04"],
                "description": "Authentication events (SSO, VPN, RDP, SSH) with timestamps and status.",
            },
            {
                "key": "uar_signoff",
                "label": "UAR Sign-Off",
                "controls": ["APD-03"],
                "description": "Periodic user access review certifications with reviewer IDs.",
            },
            {
                "key": "user_entitlements",
                "label": "User Entitlements",
                "controls": ["APD-05"],
                "description": "Granular user-to-entitlement mappings for Segregation of Duties checks.",
            },
            {
                "key": "sod_rules",
                "label": "SoD Rules",
                "controls": ["APD-05"],
                "description": "Conflicting entitlement pairs and severity ratings.",
            },
            {
                "key": "sod_mitigations",
                "label": "SoD Mitigations",
                "controls": ["APD-05"],
                "description": "Optional register of approved compensating controls and expiry dates.",
            },
        ],
    },
    {
        "id": "cm",
        "title": "Change Management",
        "subtitle": "Production change authorization, developer/approver SoD, and emergency change governance.",
        "inputs": [
            {
                "key": "change_tickets",
                "label": "Change Tickets",
                "controls": ["CM-01", "CM-02", "CM-03"],
                "description": "ITSM Normal, Standard, and Emergency change tickets with CAB approvals and PIR flags.",
            },
            {
                "key": "prod_deployments",
                "label": "Prod Deployments",
                "controls": ["CM-01", "CM-02", "CM-03"],
                "description": "CI/CD or production release logs linking deployments to change IDs.",
            },
        ],
    },
    {
        "id": "co",
        "title": "Computer Operations",
        "subtitle": "Incident SLA & self-closure, batch job failures, and backup RPO monitoring.",
        "inputs": [
            {
                "key": "incidents",
                "label": "Incidents",
                "controls": ["CO-01"],
                "description": "ServiceNow / ITSM incident log with priority, SLA flag, opener, and closer.",
            },
            {
                "key": "batch_jobs",
                "label": "Batch Jobs",
                "controls": ["CO-01"],
                "description": "Scheduled job execution log with failure status, rerun timestamps, and linked incidents.",
            },
            {
                "key": "backup_runs",
                "label": "Backup Runs",
                "controls": ["CO-01"],
                "description": "System backup execution log with next-success timestamps for RPO validation.",
            },
        ],
    },
]


@app.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/api/schema")
def get_schema() -> Dict:
    enriched_sections = []
    for sec in INPUT_SECTIONS:
        sec_copy = dict(sec)
        sec_copy["inputs"] = [
            {**inp, "columns": CANONICAL_SCHEMAS[inp["key"]]} for inp in sec["inputs"]
        ]
        enriched_sections.append(sec_copy)
    return {"sections": enriched_sections}


@app.get("/api/template/{table_name}")
def download_template(table_name: str) -> StreamingResponse:
    if table_name not in CANONICAL_SCHEMAS:
        raise HTTPException(status_code=404, detail="Unknown table name.")
    header_csv = ",".join(CANONICAL_SCHEMAS[table_name]) + "\n"
    return StreamingResponse(
        io.BytesIO(header_csv.encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{table_name}_template.csv"'},
    )


@app.post("/api/run")
async def run_itgc_audit(request: Request) -> Dict:
    _prune_old_runs(max_runs=10, max_age_hours=24)
    form = await request.form()
    period_start = str(form.get("period_start") or "2026-01-01").strip()
    period_end = str(form.get("period_end") or "2026-03-31").strip()
    try:
        dt_start = datetime.strptime(period_start, "%Y-%m-%d")
        dt_end = datetime.strptime(period_end, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="period_start and period_end must be YYYY-MM-DD.")
    if dt_start > dt_end:
        raise HTTPException(status_code=400, detail="period_start cannot be after period_end.")

    run_id = uuid.uuid4().hex[:10]
    run_dir = RUNS_DIR / run_id
    data_dir = run_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    uploaded_tables: List[str] = []
    for table_name in CANONICAL_SCHEMAS.keys():
        upload = form.get(table_name)
        if upload is not None and hasattr(upload, "read"):
            content = await upload.read()
            if len(content) > MAX_UPLOAD_BYTES:
                shutil.rmtree(run_dir, ignore_errors=True)
                raise HTTPException(status_code=413, detail=f"{table_name} exceeds 50 MB upload limit.")
            if content and content.strip():
                (data_dir / f"{table_name}.csv").write_bytes(content)
                uploaded_tables.append(table_name)

    cfg = ITGCConfig(audit_period_start=period_start, audit_period_end=period_end)
    tables, ipe_records, quarantine_df = load_and_validate_tables(data_dir)
    results = run_all_controls(tables, cfg)

    out_xlsx = run_dir / "ITGC_Workpaper.xlsx"
    generate_excel_report(out_xlsx, results, ipe_records, quarantine_df, cfg)
    # Remove raw uploaded CSVs immediately after workpaper generation
    shutil.rmtree(data_dir, ignore_errors=True)

    not_tested = sum(1 for r in results if r.status == "NOT_TESTED")
    return {
        "run_id": run_id,
        "download_url": f"/api/download/{run_id}",
        "uploaded_tables": uploaded_tables,
        "summary": {
            "controls_in_scope": len(results),
            "controls_tested": len(results) - not_tested,
            "not_tested": not_tested,
            "passed": sum(1 for r in results if r.status == "PASS"),
            "observations": sum(1 for r in results if r.status == "OBSERVATION"),
            "deficiencies": sum(1 for r in results if r.status == "DEFICIENCY"),
            "total_exceptions": sum(r.exception_count for r in results),
        },
        "controls": [
            {
                "control_id": r.control_id,
                "domain": r.domain,
                "title": r.title,
                "population_size": r.population_size,
                "exception_count": r.exception_count,
                "critical": r.critical_count,
                "high": r.high_count,
                "medium": r.medium_count,
                "low": r.low_count,
                "status": r.status,
                "summary_note": r.summary_note,
            }
            for r in results
        ],
        "ipe": [
            {
                "table_name": rec.table_name,
                "status": rec.status,
                "row_count": rec.row_count,
                "quarantined_rows": rec.quarantined_rows,
                "notes": rec.notes,
            }
            for rec in ipe_records
        ],
    }


@app.get("/api/download/{run_id}")
def download_report(run_id: str) -> FileResponse:
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=400, detail="Invalid run_id format.")
    xlsx_path = (RUNS_DIR / run_id / "ITGC_Workpaper.xlsx").resolve()
    if not str(xlsx_path).startswith(str(RUNS_DIR.resolve())) or not xlsx_path.exists():
        raise HTTPException(status_code=404, detail="Workpaper not found.")
    return FileResponse(
        path=xlsx_path,
        filename=f"ITGC_Workpaper_{run_id}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
