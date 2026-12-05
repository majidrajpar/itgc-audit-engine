"""CLI entrypoint for the ITGC Audit Engine."""

import argparse
from pathlib import Path

import pandas as pd

from config import ITGCConfig
from controls import run_all_controls
from excel_report import generate_excel_report
from ipe import load_and_validate_tables


def generate_sample_data(data_dir: Path) -> None:
    """Generate a compact canonical dataset with planted ITGC exceptions and false-positive edge cases."""
    data_dir.mkdir(parents=True, exist_ok=True)

    pd.DataFrame(
        [
            # Normal clean user
            {"user_id": "U001", "account_type": "human", "status": "Active", "department": "Finance", "role": "Analyst", "created_at": "2026-01-10 09:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # APD-01 exception: provisioned without ticket (privileged)
            {"user_id": "U002", "account_type": "human", "status": "Active", "department": "Finance", "role": "Admin", "created_at": "2026-01-15 10:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # APD-02 exception: terminated user with post-term logon
            {"user_id": "U003", "account_type": "human", "status": "Active", "department": "Sales", "role": "Manager", "created_at": "2025-06-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # APD-02 false-positive guard: garden leave (should NOT flag)
            {"user_id": "U004", "account_type": "human", "status": "Active", "department": "HR", "role": "Analyst", "created_at": "2025-05-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # APD-03 exception: dormant >90 days + missing from UAR (privileged)
            {"user_id": "U005", "account_type": "human", "status": "Active", "department": "IT", "role": "SysAdmin", "created_at": "2024-01-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # APD-04 exception: service account with interactive RDP logon
            {"user_id": "svc_erp_sync", "account_type": "service", "status": "Active", "department": "IT", "role": "Service", "created_at": "2024-01-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
            # IPE quarantine test: blank user_id
            {"user_id": "", "account_type": "human", "status": "Active", "department": "Ops", "role": "Analyst", "created_at": "2026-02-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False"},
        ]
    ).to_csv(data_dir / "iam_users.csv", index=False)

    pd.DataFrame(
        [
            {"ticket_id": "REQ-1001", "user_id": "U001", "requested_role": "Analyst", "status": "Approved", "approved_by": "MGR01", "approved_at": "2026-01-09 16:00:00"},
        ]
    ).to_csv(data_dir / "access_tickets.csv", index=False)

    pd.DataFrame(
        [
            {"user_id": "U003", "hire_date": "2025-06-01", "termination_date": "2026-02-10", "department": "Sales", "garden_leave_flag": "False"},
            {"user_id": "U004", "hire_date": "2025-05-01", "termination_date": "2026-02-15", "department": "HR", "garden_leave_flag": "True"},
        ]
    ).to_csv(data_dir / "hr_terminations.csv", index=False)

    pd.DataFrame(
        [
            {"event_id": "E001", "user_id": "U001", "logon_ts": "2026-03-25 09:15:00", "logon_type": "SSO", "status": "Success", "src_host": "LAP-01", "dst_host": "ERP-01"},
            {"event_id": "E002", "user_id": "U003", "logon_ts": "2026-02-14 22:10:00", "logon_type": "VPN", "status": "Success", "src_host": "EXT-99", "dst_host": "ERP-01"},
            {"event_id": "E003", "user_id": "U005", "logon_ts": "2025-11-01 10:00:00", "logon_type": "SSH", "status": "Success", "src_host": "ADM-01", "dst_host": "DB-01"},
            {"event_id": "E004", "user_id": "svc_erp_sync", "logon_ts": "2026-03-10 03:00:00", "logon_type": "RDP", "status": "Success", "src_host": "JUMP-01", "dst_host": "ERP-01"},
        ]
    ).to_csv(data_dir / "auth_logs.csv", index=False)

    pd.DataFrame(
        [
            {"uar_id": "UAR-Q1", "user_id": "U001", "role": "Analyst", "reviewer_id": "MGR01", "reviewed_at": "2026-03-15", "decision": "Retain"},
            {"uar_id": "UAR-Q1", "user_id": "U002", "role": "Admin", "reviewer_id": "U002", "reviewed_at": "2026-03-15", "decision": "Retain"},
        ]
    ).to_csv(data_dir / "uar_signoff.csv", index=False)

    pd.DataFrame(
        [
            {"user_id": "U002", "entitlement": "VENDOR_CREATE"},
            {"user_id": "U002", "entitlement": "PAYMENT_APPROVE"},
            {"user_id": "U001", "entitlement": "VENDOR_CREATE"},
        ]
    ).to_csv(data_dir / "user_entitlements.csv", index=False)

    pd.DataFrame(
        [
            {"rule_id": "SOD-01", "entitlement_a": "VENDOR_CREATE", "entitlement_b": "PAYMENT_APPROVE", "severity": "High", "description": "Create vendor and approve payment"},
        ]
    ).to_csv(data_dir / "sod_rules.csv", index=False)

    pd.DataFrame(columns=["user_id", "rule_id", "mitigating_control", "approved_by", "expiry_date"]).to_csv(
        data_dir / "sod_mitigations.csv", index=False
    )

    pd.DataFrame(
        [
            {"change_id": "CHG-101", "change_type": "Normal", "standard_catalog_id": "", "status": "Approved", "developer_id": "DEV01", "approver_id": "CAB01", "cab_approved_at": "2026-02-01 12:00:00", "pir_completed": "True"},
            {"change_id": "CHG-102", "change_type": "Normal", "standard_catalog_id": "", "status": "Approved", "developer_id": "DEV02", "approver_id": "DEV02", "cab_approved_at": "2026-02-05 14:00:00", "pir_completed": "True"},
            {"change_id": "CHG-103", "change_type": "Emergency", "standard_catalog_id": "", "status": "Approved", "developer_id": "DEV01", "approver_id": "CAB01", "cab_approved_at": "", "pir_completed": "False"},
            {"change_id": "CHG-104", "change_type": "Standard", "standard_catalog_id": "STD-PATCH-01", "status": "Closed", "developer_id": "DEV03", "approver_id": "AUTO", "cab_approved_at": "", "pir_completed": "True"},
        ]
    ).to_csv(data_dir / "change_tickets.csv", index=False)

    pd.DataFrame(
        [
            {"deploy_id": "DEP-01", "change_id": "CHG-101", "deployer_id": "svc_cicd", "merged_by": "REL01", "deploy_ts": "2026-02-01 15:00:00", "system": "ERP"},
            {"deploy_id": "DEP-02", "change_id": "CHG-102", "deployer_id": "svc_cicd", "merged_by": "DEV02", "deploy_ts": "2026-02-05 10:00:00", "system": "ERP"},
            {"deploy_id": "DEP-03", "change_id": "", "deployer_id": "DEV01", "merged_by": "DEV01", "deploy_ts": "2026-02-12 23:30:00", "system": "ERP"},
            {"deploy_id": "DEP-04", "change_id": "CHG-103", "deployer_id": "REL01", "merged_by": "REL01", "deploy_ts": "2026-02-20 02:00:00", "system": "ERP"},
            {"deploy_id": "DEP-05", "change_id": "CHG-104", "deployer_id": "svc_cicd", "merged_by": "REL01", "deploy_ts": "2026-02-22 04:00:00", "system": "ERP"},
        ]
    ).to_csv(data_dir / "prod_deployments.csv", index=False)

    pd.DataFrame(
        [
            {"incident_id": "INC-001", "priority": "P1", "opened_by": "OPS01", "resolved_by": "OPS02", "closed_by": "OPS02", "opened_at": "2026-02-10 08:00:00", "closed_at": "2026-02-10 18:00:00", "made_sla": "False", "problem_id": ""},
            {"incident_id": "INC-002", "priority": "P3", "opened_by": "bot_monitor", "resolved_by": "bot_monitor", "closed_by": "bot_monitor", "opened_at": "2026-02-11 03:00:00", "closed_at": "2026-02-11 03:05:00", "made_sla": "True", "problem_id": ""},
        ]
    ).to_csv(data_dir / "incidents.csv", index=False)

    pd.DataFrame(
        [
            {"job_id": "JOB-01", "job_name": "GL_NIGHTLY_POST", "run_ts": "2026-03-01 01:00:00", "status": "Failed", "rerun_success_ts": "", "linked_incident_id": ""},
            {"job_id": "JOB-02", "job_name": "AP_PAY_BATCH", "run_ts": "2026-03-02 01:00:00", "status": "Success", "rerun_success_ts": "", "linked_incident_id": ""},
        ]
    ).to_csv(data_dir / "batch_jobs.csv", index=False)

    pd.DataFrame(
        [
            {"backup_id": "BKP-01", "system": "ERP-DB", "run_ts": "2026-03-05 02:00:00", "status": "Failed", "next_success_ts": "2026-03-07 02:00:00", "linked_incident_id": ""},
            {"backup_id": "BKP-02", "system": "ERP-DB", "run_ts": "2026-03-08 02:00:00", "status": "Success", "next_success_ts": "", "linked_incident_id": ""},
        ]
    ).to_csv(data_dir / "backup_runs.csv", index=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run automated ITGC tests and generate Excel workpaper.")
    parser.add_argument("--data-dir", type=Path, default=Path("sample_data"), help="Directory containing canonical CSVs.")
    parser.add_argument("--out", type=Path, default=Path("output/ITGC_Workpaper.xlsx"), help="Output Excel file path.")
    parser.add_argument("--period-start", default="2026-01-01", help="Audit period start (YYYY-MM-DD).")
    parser.add_argument("--period-end", default="2026-03-31", help="Audit period end (YYYY-MM-DD).")
    parser.add_argument("--generate-sample", action="store_true", help="Generate sample canonical CSVs before running.")
    args = parser.parse_args()

    if args.generate_sample:
        generate_sample_data(args.data_dir)

    cfg = ITGCConfig(audit_period_start=args.period_start, audit_period_end=args.period_end)
    tables, ipe_records, quarantine_df = load_and_validate_tables(args.data_dir)
    results = run_all_controls(tables, cfg)
    out_file = generate_excel_report(args.out, results, ipe_records, quarantine_df, cfg)

    print(f"ITGC Workpaper generated: {out_file.resolve()}")
    for r in results:
        print(f"  {r.control_id} | {r.status:<11} | Pop: {r.population_size:<5} | Exc: {r.exception_count:<4} | {r.summary_note}")


if __name__ == "__main__":
    main()
