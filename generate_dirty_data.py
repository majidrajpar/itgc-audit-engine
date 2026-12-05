"""Generate dirty, real-world enterprise CSVs to stress-test the ITGC Audit Engine."""

from pathlib import Path
import pandas as pd


def build_dirty_dataset(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. iam_users.csv: extra unmapped column, blank PKs, mixed casing, whitespace, break-glass, on-leave, rehired user
    pd.DataFrame(
        [
            {"user_id": "EMP001", "account_type": "human", "status": " Active ", "department": "Finance", "role": "Analyst", "created_at": "2026-01-12 09:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-100"},
            # Unapproved privileged creation (APD-01 High + APD-04 Non-IT Priv)
            {"user_id": "EMP002", "account_type": "human", "status": "ACTIVE", "department": " Procurement ", "role": "SuperUser", "created_at": "2026-01-20 14:30:00", "disabled_at": "", "on_leave_flag": "no", "break_glass_flag": "0", "legacy_cost_center": "CC-200"},
            # Ticket approved AFTER account creation (APD-01 Medium)
            {"user_id": "EMP003", "account_type": "human", "status": "Active", "department": "Sales", "role": "Manager", "created_at": "2026-02-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-300"},
            # Terminated user with post-term logon (APD-02 Critical)
            {"user_id": "EMP004", "account_type": "human", "status": "Active", "department": "Sales", "role": "Analyst", "created_at": "2024-05-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-300"},
            # Terminated user revoked 5 days late (APD-02 Medium)
            {"user_id": "EMP005", "account_type": "human", "status": "Disabled", "department": "Finance", "role": "Analyst", "created_at": "2024-06-01 08:00:00", "disabled_at": "2026-02-20 17:00:00", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-100"},
            # Rehire edge case: terminated 2025, rehired Jan 2026 (should NOT flag APD-02)
            {"user_id": "EMP006", "account_type": "human", "status": "Active", "department": "IT", "role": "Engineer", "created_at": "2026-01-05 09:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-400"},
            # Garden leave edge case (should NOT flag APD-02)
            {"user_id": "EMP007", "account_type": "human", "status": "Active", "department": "Legal", "role": "Counsel", "created_at": "2024-01-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-500"},
            # Dormant >90d + unreviewed privileged ITAdmin (APD-03 High)
            {"user_id": "EMP008", "account_type": "human", "status": "Active", "department": "IT", "role": "ITAdmin", "created_at": "2023-01-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-400"},
            # Break-glass account dormant >90d (should NOT flag APD-03)
            {"user_id": "BG_ROOT", "account_type": "human", "status": "Active", "department": "IT", "role": "Root", "created_at": "2022-01-01 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "True", "legacy_cost_center": "CC-400"},
            # Long-term leave dormant >90d (should NOT flag APD-03)
            {"user_id": "EMP009", "account_type": "human", "status": "Active", "department": "HR", "role": "Analyst", "created_at": "2023-03-01 08:00:00", "disabled_at": "", "on_leave_flag": "Yes", "break_glass_flag": "False", "legacy_cost_center": "CC-600"},
            # Service account with interactive RDP logon (APD-04 High)
            {"user_id": "svc_payroll_etl", "account_type": "service", "status": "Active", "department": "IT", "role": "Service", "created_at": "2026-01-10 08:00:00", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-400"},
            # Dirty rows: blank user_id (quarantined) & bad timestamp
            {"user_id": "", "account_type": "human", "status": "Active", "department": "Ops", "role": "Analyst", "created_at": "not-a-date", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-999"},
            {"user_id": "   ", "account_type": "human", "status": "Active", "department": "Ops", "role": "Analyst", "created_at": "2026/13/45", "disabled_at": "", "on_leave_flag": "False", "break_glass_flag": "False", "legacy_cost_center": "CC-999"},
        ]
    ).to_csv(out_dir / "iam_users.csv", index=False)

    # 2. access_tickets.csv: missing 'requested_role' intentionally to trigger SCHEMA_DRIFT in IPE_Check
    pd.DataFrame(
        [
            {"ticket_id": "REQ-01", "user_id": "EMP001", "status": "Approved", "approved_by": "MGR01", "approved_at": "2026-01-11 15:00:00"},
            {"ticket_id": "REQ-02", "user_id": "EMP003", "status": "Approved", "approved_by": "MGR02", "approved_at": "2026-02-04 11:00:00"},
            {"ticket_id": "REQ-03", "user_id": "EMP006", "status": "Approved", "approved_by": "MGR03", "approved_at": "2026-01-04 10:00:00"},
        ]
    ).to_csv(out_dir / "access_tickets.csv", index=False)

    # 3. hr_terminations.csv: includes rehire history for EMP006 + garden leave for EMP007
    pd.DataFrame(
        [
            {"user_id": "EMP004", "hire_date": "2024-05-01", "termination_date": "2026-02-10", "department": "Sales", "garden_leave_flag": "False"},
            {"user_id": "EMP005", "hire_date": "2024-06-01", "termination_date": "2026-02-15", "department": "Finance", "garden_leave_flag": "False"},
            {"user_id": "EMP006", "hire_date": "2023-01-01", "termination_date": "2025-08-01", "department": "IT", "garden_leave_flag": "False"},
            {"user_id": "EMP006", "hire_date": "2026-01-05", "termination_date": "", "department": "IT", "garden_leave_flag": "False"},
            {"user_id": "EMP007", "hire_date": "2024-01-01", "termination_date": "2026-02-01", "department": "Legal", "garden_leave_flag": "True"},
        ]
    ).to_csv(out_dir / "hr_terminations.csv", index=False)

    # 4. auth_logs.csv: post-term logon, dormant, service-account interactive RDP + automated API (should ignore API)
    pd.DataFrame(
        [
            {"event_id": "A01", "user_id": "EMP001", "logon_ts": "2026-03-20 09:00:00", "logon_type": "SSO", "status": "Success", "src_host": "LAP-1", "dst_host": "ERP"},
            {"event_id": "A02", "user_id": "EMP004", "logon_ts": "2026-02-18 23:14:00", "logon_type": "VPN", "status": "Success", "src_host": "EXT-4", "dst_host": "ERP"},
            {"event_id": "A03", "user_id": "EMP006", "logon_ts": "2026-03-22 10:00:00", "logon_type": "SSO", "status": "Success", "src_host": "LAP-6", "dst_host": "ERP"},
            {"event_id": "A04", "user_id": "EMP008", "logon_ts": "2025-10-01 08:00:00", "logon_type": "SSH", "status": "Success", "src_host": "ADM-1", "dst_host": "DB-1"},
            {"event_id": "A05", "user_id": "BG_ROOT", "logon_ts": "2025-01-01 01:00:00", "logon_type": "Console", "status": "Success", "src_host": "CON-1", "dst_host": "DB-1"},
            {"event_id": "A06", "user_id": "svc_payroll_etl", "logon_ts": "2026-03-01 02:00:00", "logon_type": "API", "status": "Success", "src_host": "ETL-1", "dst_host": "ERP"},
            {"event_id": "A07", "user_id": "svc_payroll_etl", "logon_ts": "2026-03-14 21:45:00", "logon_type": "RDP", "status": "Success", "src_host": "JUMP-9", "dst_host": "ERP"},
            {"event_id": "A08", "user_id": "EMP002", "logon_ts": "GARBAGE_DATE", "logon_type": "SSO", "status": "Failed", "src_host": "LAP-2", "dst_host": "ERP"},
        ]
    ).to_csv(out_dir / "auth_logs.csv", index=False)

    # 5. uar_signoff.csv: self-certification by EMP002
    pd.DataFrame(
        [
            {"uar_id": "UAR-2026Q1", "user_id": "EMP001", "role": "Analyst", "reviewer_id": "MGR01", "reviewed_at": "2026-03-10", "decision": "Retain"},
            {"uar_id": "UAR-2026Q1", "user_id": "EMP002", "role": "SuperUser", "reviewer_id": "EMP002", "reviewed_at": "2026-03-10", "decision": "Retain"},
        ]
    ).to_csv(out_dir / "uar_signoff.csv", index=False)

    # 6. user_entitlements, sod_rules, sod_mitigations: one unmitigated High, one mitigated Low
    pd.DataFrame(
        [
            {"user_id": "EMP002", "entitlement": "VENDOR_CREATE"},
            {"user_id": "EMP002", "entitlement": "PAYMENT_RELEASE"},
            {"user_id": "EMP003", "entitlement": "VENDOR_CREATE"},
            {"user_id": "EMP003", "entitlement": "PAYMENT_RELEASE"},
        ]
    ).to_csv(out_dir / "user_entitlements.csv", index=False)

    pd.DataFrame(
        [
            {"rule_id": "SOD-FIN-01", "entitlement_a": "VENDOR_CREATE", "entitlement_b": "PAYMENT_RELEASE", "severity": "High", "description": "Vendor master maintenance + payment release"},
        ]
    ).to_csv(out_dir / "sod_rules.csv", index=False)

    pd.DataFrame(
        [
            {"user_id": "EMP003", "rule_id": "SOD-FIN-01", "mitigating_control": "CFO monthly bank-change review", "approved_by": "CFO", "expiry_date": "2026-12-31"},
        ]
    ).to_csv(out_dir / "sod_mitigations.csv", index=False)

    # 7. change_tickets & prod_deployments: unapproved deploy, deployed before CAB, CI/CD self-merge, late emergency retro approval, clean standard change
    pd.DataFrame(
        [
            {"change_id": "CHG-201", "change_type": "Normal", "standard_catalog_id": "", "status": "Approved", "developer_id": "DEV_A", "approver_id": "CAB_1", "cab_approved_at": "2026-02-02 14:00:00", "pir_completed": "True"},
            {"change_id": "CHG-202", "change_type": "Normal", "standard_catalog_id": "", "status": "Pending", "developer_id": "DEV_B", "approver_id": "CAB_1", "cab_approved_at": "", "pir_completed": "False"},
            {"change_id": "CHG-203", "change_type": "Emergency", "standard_catalog_id": "", "status": "Approved", "developer_id": "DEV_C", "approver_id": "CAB_1", "cab_approved_at": "2026-03-18 10:00:00", "pir_completed": "True"},
            {"change_id": "CHG-204", "change_type": "Standard", "standard_catalog_id": "STD-OS-PATCH", "status": "Closed", "developer_id": "DEV_A", "approver_id": "AUTO", "cab_approved_at": "", "pir_completed": "True"},
        ]
    ).to_csv(out_dir / "change_tickets.csv", index=False)

    pd.DataFrame(
        [
            # Deployed BEFORE CAB approval + CI/CD traced to DEV_A self-merge
            {"deploy_id": "D-01", "change_id": "CHG-201", "deployer_id": "github-actions", "merged_by": "DEV_A", "deploy_ts": "2026-02-02 10:00:00", "system": "ERP"},
            # Deployed with Pending ticket
            {"deploy_id": "D-02", "change_id": "CHG-202", "deployer_id": "REL_1", "merged_by": "REL_1", "deploy_ts": "2026-02-10 18:00:00", "system": "ERP"},
            # Deployed with NO ticket at all
            {"deploy_id": "D-03", "change_id": "", "deployer_id": "DEV_B", "merged_by": "DEV_B", "deploy_ts": "2026-02-14 23:00:00", "system": "Billing"},
            # Emergency deployed Mar 6, retro-approved Mar 18 (>5 business days)
            {"deploy_id": "D-04", "change_id": "CHG-203", "deployer_id": "REL_1", "merged_by": "REL_1", "deploy_ts": "2026-03-06 22:00:00", "system": "ERP"},
            # Pre-approved Standard change (should NOT flag CM-01)
            {"deploy_id": "D-05", "change_id": "CHG-204", "deployer_id": "github-actions", "merged_by": "REL_1", "deploy_ts": "2026-03-10 04:00:00", "system": "ERP"},
        ]
    ).to_csv(out_dir / "prod_deployments.csv", index=False)

    # 8. incidents, batch_jobs, backup_runs
    pd.DataFrame(
        [
            {"incident_id": "INC-901", "priority": "1 - Critical", "opened_by": "OPS_A", "resolved_by": "OPS_A", "closed_by": "OPS_A", "opened_at": "2026-02-01 09:00:00", "closed_at": "2026-02-02 09:00:00", "made_sla": "false", "problem_id": ""},
            {"incident_id": "INC-902", "priority": "3 - Moderate", "opened_by": "datadog_bot", "resolved_by": "datadog_bot", "closed_by": "datadog_bot", "opened_at": "2026-02-03 02:00:00", "closed_at": "2026-02-03 02:02:00", "made_sla": "true", "problem_id": ""},
        ]
    ).to_csv(out_dir / "incidents.csv", index=False)

    pd.DataFrame(
        [
            {"job_id": "J-01", "job_name": "REVENUE_RECON", "run_ts": "2026-03-01 01:00:00", "status": "Aborted", "rerun_success_ts": "", "linked_incident_id": ""},
            {"job_id": "J-02", "job_name": "INV_SYNC", "run_ts": "2026-03-02 01:00:00", "status": "Failed", "rerun_success_ts": "2026-03-02 02:30:00", "linked_incident_id": ""},
        ]
    ).to_csv(out_dir / "batch_jobs.csv", index=False)

    pd.DataFrame(
        [
            {"backup_id": "BK-01", "system": "SAP-PRD", "run_ts": "2026-03-10 02:00:00", "status": "Missed", "next_success_ts": "2026-03-12 02:00:00", "linked_incident_id": ""},
        ]
    ).to_csv(out_dir / "backup_runs.csv", index=False)

    print(f"Dirty stress-test datasets generated in: {out_dir.resolve()}")


if __name__ == "__main__":
    build_dirty_dataset(Path(__file__).resolve().parent / "dirty_data")
