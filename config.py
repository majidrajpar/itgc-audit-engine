"""Configuration, thresholds, and canonical input schemas for the ITGC Audit Engine."""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class ITGCConfig:
    audit_period_start: str = "2026-01-01"
    audit_period_end: str = "2026-03-31"

    # APD thresholds
    term_sla_hours_privileged: int = 24
    term_sla_hours_standard: int = 48
    dormant_days_threshold: int = 90
    privileged_roles: List[str] = field(
        default_factory=lambda: [
            "admin",
            "itadmin",
            "superuser",
            "sysadmin",
            "dba",
            "root",
            "domain_admin",
            "security_admin",
        ]
    )
    it_departments: List[str] = field(
        default_factory=lambda: [
            "it",
            "information technology",
            "infosec",
            "cybersecurity",
            "engineering",
            "infrastructure",
            "platform",
        ]
    )
    service_account_prefixes: List[str] = field(
        default_factory=lambda: ["svc_", "srv_", "bot_", "sys_", "app_", "shared_", "admin_"]
    )
    interactive_logon_types: List[str] = field(
        default_factory=lambda: ["interactive", "rdp", "ssh", "console", "vpn", "sso"]
    )

    # CM thresholds
    emergency_retro_approval_bdays: int = 5
    cicd_service_principals: List[str] = field(
        default_factory=lambda: ["svc_cicd", "github-actions", "gitlab-runner", "jenkins", "azure-devops"]
    )

    # CO thresholds
    backup_rpo_hours: int = 24
    batch_rerun_sla_hours: int = 4
    automated_bot_users: List[str] = field(
        default_factory=lambda: ["bot_monitor", "svc_servicenow", "nagios_bot", "datadog_bot", "auto_remediate"]
    )


# Canonical table schemas: required columns per input CSV.
# Extra columns are preserved; missing required columns are logged in IPE_Check.
CANONICAL_SCHEMAS: Dict[str, List[str]] = {
    "hr_terminations": ["user_id", "hire_date", "termination_date", "department", "garden_leave_flag"],
    "iam_users": [
        "user_id",
        "account_type",
        "status",
        "department",
        "role",
        "created_at",
        "disabled_at",
        "on_leave_flag",
        "break_glass_flag",
    ],
    "access_tickets": ["ticket_id", "user_id", "requested_role", "status", "approved_by", "approved_at"],
    "auth_logs": ["event_id", "user_id", "logon_ts", "logon_type", "status", "src_host", "dst_host"],
    "uar_signoff": ["uar_id", "user_id", "role", "reviewer_id", "reviewed_at", "decision"],
    "user_entitlements": ["user_id", "entitlement"],
    "sod_rules": ["rule_id", "entitlement_a", "entitlement_b", "severity", "description"],
    "sod_mitigations": ["user_id", "rule_id", "mitigating_control", "approved_by", "expiry_date"],
    "change_tickets": [
        "change_id",
        "change_type",
        "standard_catalog_id",
        "status",
        "developer_id",
        "approver_id",
        "cab_approved_at",
        "pir_completed",
    ],
    "prod_deployments": ["deploy_id", "change_id", "deployer_id", "merged_by", "deploy_ts", "system"],
    "incidents": [
        "incident_id",
        "priority",
        "opened_by",
        "resolved_by",
        "closed_by",
        "opened_at",
        "closed_at",
        "made_sla",
        "problem_id",
    ],
    "batch_jobs": ["job_id", "job_name", "run_ts", "status", "rerun_success_ts", "linked_incident_id"],
    "backup_runs": ["backup_id", "system", "run_ts", "status", "next_success_ts", "linked_incident_id"],
}
