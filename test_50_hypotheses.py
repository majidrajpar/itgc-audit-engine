"""50-Hypothesis Verification & Benchmark Suite for the ITGC Audit Engine & Excel Workpaper."""

import sys
import time
from pathlib import Path
from typing import Callable, List, Tuple

import openpyxl
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import api  # noqa: E402
from generate_dirty_data import build_dirty_dataset  # noqa: E402


def run_suite() -> None:
    dirty_dir = BASE_DIR / "dirty_data"
    build_dirty_dataset(dirty_dir)

    client = TestClient(api.app)

    # 1. Run full dirty upload via API and time it
    t0 = time.perf_counter()
    files_payload = {}
    opened_handles = []
    for csv_path in sorted(dirty_dir.glob("*.csv")):
        fh = csv_path.open("rb")
        opened_handles.append(fh)
        files_payload[csv_path.stem] = (csv_path.name, fh, "text/csv")

    resp_full = client.post(
        "/api/run",
        data={"period_start": "2026-01-01", "period_end": "2026-03-31"},
        files=files_payload,
    )
    elapsed_full = time.perf_counter() - t0
    for fh in opened_handles:
        fh.close()

    assert resp_full.status_code == 200, f"Full API run failed: {resp_full.status_code}"
    full_json = resp_full.json()

    # Download generated Excel workpaper
    dl_resp = client.get(full_json["download_url"])
    assert dl_resp.status_code == 200
    xlsx_path = BASE_DIR / "output" / "ITGC_Live_Dirty_Verified.xlsx"
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    xlsx_path.write_bytes(dl_resp.content)

    wb = openpyxl.load_workbook(xlsx_path, data_only=False)

    # 2. Run empty upload and partial upload via API
    resp_empty = client.post("/api/run", data={"period_start": "2026-01-01", "period_end": "2026-03-31"})
    empty_json = resp_empty.json()

    with (dirty_dir / "iam_users.csv").open("rb") as f_iam:
        resp_partial_iam = client.post(
            "/api/run",
            data={"period_start": "2026-01-01", "period_end": "2026-03-31"},
            files={"iam_users": ("iam_users.csv", f_iam, "text/csv")},
        )
    partial_iam_json = resp_partial_iam.json()

    # Helpers to read sheet rows as dicts
    def sheet_dicts(name: str) -> List[dict]:
        ws = wb[name]
        rows = list(ws.iter_rows(values_only=True))
        headers = [str(h) for h in rows[0]]
        return [dict(zip(headers, r)) for r in rows[1:]]

    cm_rows = {r["Control ID"]: r for r in sheet_dicts("Control_Matrix")}
    ipe_rows = {r["Table"]: r for r in sheet_dicts("IPE_Check")}
    q_rows = sheet_dicts("Quarantined_Rows")

    exc_apd01 = sheet_dicts("Exc_APD_01")
    exc_apd02 = sheet_dicts("Exc_APD_02")
    exc_apd03 = sheet_dicts("Exc_APD_03")
    exc_apd04 = sheet_dicts("Exc_APD_04")
    exc_apd05 = sheet_dicts("Exc_APD_05")
    exc_cm01 = sheet_dicts("Exc_CM_01")
    exc_cm02 = sheet_dicts("Exc_CM_02")
    exc_cm03 = sheet_dicts("Exc_CM_03")
    exc_co01 = sheet_dicts("Exc_CO_01")

    # Define 50 explicit hypotheses: (ID, Category, Hypothesis Statement, CheckFn)
    hypotheses: List[Tuple[str, str, str, Callable[[], bool]]] = [
        # --- Group 1: IPE & Data Integrity (H01-H10) ---
        ("H01", "IPE", "All 13 canonical tables are logged in IPE_Check.", lambda: len(ipe_rows) == 13),
        ("H02", "IPE", "Every uploaded file has a 16-char SHA-256 hash in IPE_Check.", lambda: all(len(str(r["SHA-256 (16)"])) == 16 for r in ipe_rows.values())),
        ("H03", "IPE", "access_tickets missing 'requested_role' triggers SCHEMA_DRIFT without crashing.", lambda: ipe_rows["access_tickets"]["Status"] == "SCHEMA_DRIFT" and "requested_role" in str(ipe_rows["access_tickets"]["Missing Columns"])),
        ("H04", "IPE", "iam_users extra column 'legacy_cost_center' is recorded in Extra Columns.", lambda: "legacy_cost_center" in str(ipe_rows["iam_users"]["Extra Columns"])),
        ("H05", "IPE", "iam_users blank/whitespace primary keys trigger QUARANTINED_ROWS.", lambda: ipe_rows["iam_users"]["Status"] == "QUARANTINED_ROWS"),
        ("H06", "IPE", "Exactly 2 malformed blank-key rows are quarantined in Quarantined_Rows.", lambda: len(q_rows) == 2 and ipe_rows["iam_users"]["Quarantined"] == 2),
        ("H07", "IPE", "Valid row count for iam_users excludes the 2 quarantined rows (11 valid).", lambda: ipe_rows["iam_users"]["Valid Rows"] == 11),
        ("H08", "IPE", "Malformed timestamp 'GARBAGE_DATE' in auth_logs does not crash date coverage.", lambda: ipe_rows["auth_logs"]["Date Min"] == "2025-01-01" and ipe_rows["auth_logs"]["Date Max"] == "2026-03-22"),
        ("H09", "IPE", "sod_mitigations loads cleanly with PASS status.", lambda: ipe_rows["sod_mitigations"]["Status"] == "PASS"),
        ("H10", "IPE", "Quarantined_Rows tab includes source_table and quarantine_reason columns.", lambda: all(r["source_table"] == "iam_users" and "user_id" in r["quarantine_reason"] for r in q_rows)),

        # --- Group 2: Access to Programs & Data (H11-H22) ---
        ("H11", "APD-01", "Unapproved privileged user EMP002 is flagged as High severity.", lambda: any(r["user_id"] == "EMP002" and r["severity"] == "High" for r in exc_apd01)),
        ("H12", "APD-01", "Retroactively approved user EMP003 (approved after creation) is flagged Medium.", lambda: any(r["user_id"] == "EMP003" and r["severity"] == "Medium" for r in exc_apd01)),
        ("H13", "APD-01", "Cleanly provisioned user EMP001 is NOT flagged in APD-01.", lambda: all(r["user_id"] != "EMP001" for r in exc_apd01)),
        ("H14", "APD-01", "Service account svc_payroll_etl created in-period is excluded from human provisioning.", lambda: all(r["user_id"] != "svc_payroll_etl" for r in exc_apd01)),
        ("H15", "APD-02", "Terminated user EMP004 with post-term VPN logon is flagged Critical.", lambda: any(r["user_id"] == "EMP004" and r["severity"] == "Critical" for r in exc_apd02)),
        ("H16", "APD-02", "Terminated user EMP005 disabled 5 days late is flagged Medium.", lambda: any(r["user_id"] == "EMP005" and r["severity"] == "Medium" for r in exc_apd02)),
        ("H17", "APD-02", "Rehire EMP006 (terminated 2025, rehired Jan 2026) is NOT false-positived.", lambda: all(r["user_id"] != "EMP006" for r in exc_apd02)),
        ("H18", "APD-02", "Garden-leave user EMP007 is NOT false-positived in APD-02.", lambda: all(r["user_id"] != "EMP007" for r in exc_apd02)),
        ("H19", "APD-03", "Self-certified UAR user EMP002 is flagged High in APD-03.", lambda: any(r["user_id"] == "EMP002" and "Self-Certified" in r["exception_type"] for r in exc_apd03)),
        ("H20", "APD-03", "Dormant privileged ITAdmin EMP008 is flagged for both dormancy and missing UAR.", lambda: sum(1 for r in exc_apd03 if r["user_id"] == "EMP008") == 2),
        ("H21", "APD-03", "Break-glass BG_ROOT and long-term leave EMP009 are excluded from dormancy.", lambda: all(r["user_id"] not in ("BG_ROOT", "EMP009") for r in exc_apd03)),
        ("H22", "APD-04", "Non-IT SuperUser EMP002 and interactive RDP on svc_payroll_etl are flagged; API logon ignored.", lambda: len(exc_apd04) == 2 and any(r["user_id"] == "EMP002" for r in exc_apd04) and any(r["user_id"] == "svc_payroll_etl" and r["logon_type"] == "RDP" for r in exc_apd04)),
        ("H23", "APD-05", "Unmitigated SoD EMP002 is High; mitigated SoD EMP003 is downgraded to Low.", lambda: any(r["user_id"] == "EMP002" and r["severity"] == "High" and r["mitigated"] == "No" for r in exc_apd05) and any(r["user_id"] == "EMP003" and r["severity"] == "Low" and r["mitigated"] == "Yes" for r in exc_apd05)),

        # --- Group 3: Change Management (H24-H31) ---
        ("H24", "CM-01", "Production deploy D-03 with no Change ID is flagged Critical.", lambda: any(r["deploy_id"] == "D-03" and r["severity"] == "Critical" for r in exc_cm01)),
        ("H25", "CM-01", "Production deploy D-02 with Pending ticket is flagged High.", lambda: any(r["deploy_id"] == "D-02" and r["severity"] == "High" for r in exc_cm01)),
        ("H26", "CM-01", "Production deploy D-01 deployed prior to CAB approval is flagged High.", lambda: any(r["deploy_id"] == "D-01" and "Prior to CAB" in r["exception_type"] for r in exc_cm01)),
        ("H27", "CM-01", "Pre-approved Standard change D-05 (STD-OS-PATCH) is excluded from CM-01 exceptions.", lambda: all(r["deploy_id"] != "D-05" for r in exc_cm01)),
        ("H28", "CM-02", "CI/CD service principal 'github-actions' traces to merged_by DEV_A and flags self-deploy.", lambda: any(r["deploy_id"] == "D-01" and r["effective_deployer"] == "dev_a" for r in exc_cm02)),
        ("H29", "CM-02", "Independent release manager REL_1 on D-04/D-05 is NOT flagged in CM-02.", lambda: all(r["deploy_id"] not in ("D-04", "D-05") for r in exc_cm02)),
        ("H30", "CM-03", "Emergency change CHG-203 retro-approved >5 business days late is flagged Medium.", lambda: len(exc_cm03) == 1 and exc_cm03[0]["change_id"] == "CHG-203" and exc_cm03[0]["severity"] == "Medium"),
        ("H31", "CM-03", "CM-03 overall rating is OBSERVATION (only Medium exception, 0 Crit/High).", lambda: cm_rows["CM-03"]["Rating"] == "OBSERVATION"),

        # --- Group 4: Computer Operations (H32-H37) ---
        ("H32", "CO-01", "Critical incident INC-901 breaching SLA is flagged Medium.", lambda: any(r["record_id"] == "INC-901" and r["severity"] == "Medium" for r in exc_co01)),
        ("H33", "CO-01", "Human self-closed incident INC-901 (OPS_A) is flagged Low.", lambda: any(r["record_id"] == "INC-901" and r["severity"] == "Low" for r in exc_co01)),
        ("H34", "CO-01", "Automated datadog_bot self-closed incident INC-902 is NOT flagged.", lambda: all(r["record_id"] != "INC-902" for r in exc_co01)),
        ("H35", "CO-01", "Aborted batch job J-01 with no incident or rerun is flagged High.", lambda: any(r["record_id"] == "J-01" and r["severity"] == "High" for r in exc_co01)),
        ("H36", "CO-01", "Failed batch job J-02 rerun cleanly within 4h SLA is NOT flagged.", lambda: all(r["record_id"] != "J-02" for r in exc_co01)),
        ("H37", "CO-01", "Missed backup BK-01 exceeding 24h RPO is flagged High.", lambda: any(r["record_id"] == "BK-01" and r["severity"] == "High" for r in exc_co01)),

        # --- Group 5: Excel Workpaper Structure & Reconciliation (H38-H45) ---
        ("H38", "Excel", "Workbook contains Executive_Summary, Control_Matrix, IPE_Check, and Quarantined_Rows.", lambda: all(s in wb.sheetnames for s in ["Executive_Summary", "Control_Matrix", "IPE_Check", "Quarantined_Rows"])),
        ("H39", "Excel", "All 9 controls appear in Control_Matrix.", lambda: len(cm_rows) == 9),
        ("H40", "Excel", "Total exceptions in Executive_Summary reconciles 100% with sum of Control_Matrix.", lambda: wb["Executive_Summary"]["B12"].value == sum(r["Exceptions"] for r in cm_rows.values())),
        ("H41", "Excel", "Every exception tab row count matches its Control_Matrix exception count.", lambda: all(len(sheet_dicts(f"Exc_{cid.replace('-', '_')}")) == cm_rows[cid]["Exceptions"] for cid in cm_rows)),
        ("H42", "Excel", "Control_Matrix links each exception tab with a valid internal hyperlink.", lambda: all(wb["Control_Matrix"].cell(row=i, column=13).hyperlink is not None for i in range(2, 11))),
        ("H43", "Excel", "Every exception tab has frozen header row (A2) and auto-filter enabled.", lambda: all(wb[s].freeze_panes == "A2" and wb[s].auto_filter.ref is not None for s in wb.sheetnames if s.startswith("Exc_"))),
        ("H44", "Excel", "Every exception tab includes blank Management_Response, Owner, Target_Remediation_Date columns.", lambda: all({"Management_Response", "Owner", "Target_Remediation_Date"}.issubset(set(sheet_dicts(s)[0].keys())) for s in wb.sheetnames if s.startswith("Exc_"))),
        ("H45", "Excel", "Exception rate in Control_Matrix equals Exceptions / Population for every tested control.", lambda: all(abs(r["Exception Rate"] - (r["Exceptions"] / r["Population"])) < 1e-6 for r in cm_rows.values() if r["Population"] > 0)),

        # --- Group 6: Partial/Empty Upload & Performance Benchmarks (H46-H50) ---
        ("H46", "API", "Empty upload marks all 9 controls NOT_TESTED with 'Data was not provided'.", lambda: empty_json["summary"]["not_tested"] == 9 and all("Data was not provided" in c["summary_note"] for c in empty_json["controls"])),
        ("H47", "API", "Empty upload marks all 13 IPE tables as NOT_PROVIDED.", lambda: all(r["status"] == "NOT_PROVIDED" for r in empty_json["ipe"])),
        ("H48", "API", "Uploading only iam_users tests APD-04 and marks the other 8 controls NOT_TESTED.", lambda: partial_iam_json["summary"]["controls_tested"] == 1 and partial_iam_json["summary"]["not_tested"] == 8 and any(c["control_id"] == "APD-04" and c["status"] == "DEFICIENCY" for c in partial_iam_json["controls"])),
        ("H49", "API", "CSV template endpoint returns valid header CSV for every canonical table.", lambda: all(client.get(f"/api/template/{t}").status_code == 200 for t in ipe_rows.keys())),
        ("H50", "Benchmark", "End-to-end full dirty upload + 9 controls + Excel generation completes in < 2.0s.", lambda: elapsed_full < 2.0),
    ]

    passed = 0
    failed = []
    for hid, cat, desc, fn in hypotheses:
        ok = False
        err = ""
        try:
            ok = bool(fn())
        except Exception as exc:
            err = f" ({exc})"
        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        else:
            failed.append((hid, cat, desc, err))
        print(f"[{status}] {hid} ({cat:<9}) | {desc}{err}")

    print("-" * 78)
    print(f"BENCHMARK SUMMARY: {passed}/{len(hypotheses)} hypotheses passed | Full E2E latency: {elapsed_full*1000:.1f} ms")
    print(f"Verified Workpaper: {xlsx_path.resolve()}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    run_suite()
