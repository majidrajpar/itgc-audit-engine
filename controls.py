"""Comprehensive ITGC automated control tests (APD-01 through CO-01)."""

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd

from config import ITGCConfig


@dataclass
class ControlResult:
    control_id: str
    domain: str
    title: str
    population_size: int
    exception_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    status: str  # PASS, OBSERVATION, DEFICIENCY, INCOMPLETE
    summary_note: str
    exceptions_df: pd.DataFrame


def _is_true(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def _is_privileged(role_series: pd.Series, cfg: ITGCConfig) -> pd.Series:
    priv = {r.lower() for r in cfg.privileged_roles}
    return role_series.astype(str).str.strip().str.lower().isin(priv)


def _is_service_account(user_series: pd.Series, acct_type_series: pd.Series, cfg: ITGCConfig) -> pd.Series:
    u_low = user_series.astype(str).str.strip().str.lower()
    t_low = acct_type_series.astype(str).str.strip().str.lower()
    prefix_match = pd.Series(False, index=user_series.index)
    for p in cfg.service_account_prefixes:
        prefix_match = prefix_match | u_low.str.startswith(p)
    return prefix_match | t_low.isin(["service", "system", "shared", "generic", "bot"])


def _rate_control(pop: int, exc_df: pd.DataFrame, not_provided_reason: str = "") -> tuple:
    if not_provided_reason:
        return 0, 0, 0, 0, "NOT_TESTED", not_provided_reason
    if exc_df.empty:
        return 0, 0, 0, 0, "PASS", f"0 exceptions across {pop} tested records."
    sev = exc_df["severity"].astype(str).str.upper()
    crit = int((sev == "CRITICAL").sum())
    high = int((sev == "HIGH").sum())
    med = int((sev == "MEDIUM").sum())
    low = int((sev == "LOW").sum())
    if crit > 0 or high > 0:
        status = "DEFICIENCY"
    else:
        status = "OBSERVATION"
    return crit, high, med, low, status, f"{len(exc_df)} exceptions ({crit} Crit, {high} High, {med} Med, {low} Low)."


def _finalize(
    control_id: str,
    domain: str,
    title: str,
    pop: int,
    exc_rows: List[dict],
    incomplete_reason: str = "",
) -> ControlResult:
    exc_df = pd.DataFrame(exc_rows)
    if not exc_df.empty:
        exc_df["Management_Response"] = ""
        exc_df["Owner"] = ""
        exc_df["Target_Remediation_Date"] = ""
    crit, high, med, low, status, note = _rate_control(pop, exc_df, incomplete_reason)
    return ControlResult(
        control_id=control_id,
        domain=domain,
        title=title,
        population_size=pop,
        exception_count=len(exc_df),
        critical_count=crit,
        high_count=high,
        medium_count=med,
        low_count=low,
        status=status,
        summary_note=note,
        exceptions_df=exc_df,
    )


def test_apd_01_provisioning(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    iam = tables["iam_users"].copy()
    tickets = tables["access_tickets"].copy()
    missing = [name for name, df in [("iam_users", iam), ("access_tickets", tickets)] if df.empty]
    if missing:
        return _finalize(
            "APD-01",
            "Access to Programs & Data",
            "Provisioning Authorization",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    p_start = pd.to_datetime(cfg.audit_period_start)
    p_end = pd.to_datetime(cfg.audit_period_end) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)

    iam["created_dt"] = pd.to_datetime(iam["created_at"], errors="coerce")
    in_period = iam[(iam["created_dt"] >= p_start) & (iam["created_dt"] <= p_end)].copy()
    # Operational filter: exclude allowlisted service accounts
    is_svc = _is_service_account(in_period["user_id"], in_period["account_type"], cfg)
    pop_df = in_period[~is_svc].copy()

    approved_t = tickets[tickets["status"].str.strip().str.lower() == "approved"].copy()
    approved_t["approved_dt"] = pd.to_datetime(approved_t["approved_at"], errors="coerce")
    earliest_app = (
        approved_t.groupby("user_id", as_index=False)
        .agg(ticket_id=("ticket_id", "first"), approved_dt=("approved_dt", "min"), approved_by=("approved_by", "first"))
    )

    merged = pop_df.merge(earliest_app, on="user_id", how="left")
    priv_mask = _is_privileged(merged["role"], cfg)

    exc_rows = []
    for idx, row in merged.iterrows():
        is_priv = bool(priv_mask.loc[idx])
        sev = "High" if is_priv else "Medium"
        if pd.isna(row["ticket_id"]):
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "department": row["department"],
                    "role": row["role"],
                    "created_at": row["created_at"],
                    "ticket_id": "",
                    "approved_at": "",
                    "exception_type": "Provisioned Without Approved Ticket",
                    "severity": sev,
                }
            )
        elif pd.notna(row["approved_dt"]) and row["approved_dt"] > row["created_dt"]:
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "department": row["department"],
                    "role": row["role"],
                    "created_at": row["created_at"],
                    "ticket_id": row["ticket_id"],
                    "approved_at": str(row["approved_dt"]),
                    "exception_type": "Ticket Approved After Account Creation",
                    "severity": sev,
                }
            )

    return _finalize("APD-01", "Access to Programs & Data", "Provisioning Authorization", len(pop_df), exc_rows)


def test_apd_02_terminations(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    hr = tables["hr_terminations"].copy()
    iam = tables["iam_users"].copy()
    auth = tables["auth_logs"].copy()
    missing = [name for name, df in [("hr_terminations", hr), ("iam_users", iam)] if df.empty]
    if missing:
        return _finalize(
            "APD-02",
            "Access to Programs & Data",
            "Termination Revocation",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    hr["hire_dt"] = pd.to_datetime(hr["hire_date"], errors="coerce")
    hr["term_dt"] = pd.to_datetime(hr["termination_date"], errors="coerce")
    # Operational filter: handle rehires by keeping latest hire/term record per user_id
    hr = hr.sort_values(["user_id", "hire_dt"]).drop_duplicates(subset=["user_id"], keep="last")
    # Exclude active garden-leave / notice-period exceptions
    hr = hr[~_is_true(hr["garden_leave_flag"])].copy()
    hr = hr[hr["term_dt"].notna()].copy()

    p_end = pd.to_datetime(cfg.audit_period_end)
    iam["disabled_dt"] = pd.to_datetime(iam["disabled_at"], errors="coerce")
    merged = hr.merge(iam[["user_id", "status", "role", "disabled_dt"]], on="user_id", how="inner")

    # Successful auth events per user
    if not auth.empty:
        auth_ok = auth[auth["status"].str.strip().str.lower().isin(["success", "ok", "0", "allowed"])].copy()
        auth_ok["logon_dt"] = pd.to_datetime(auth_ok["logon_ts"], errors="coerce")
        last_logon = auth_ok.groupby("user_id", as_index=False)["logon_dt"].max()
        merged = merged.merge(last_logon, on="user_id", how="left")
    else:
        merged["logon_dt"] = pd.NaT

    priv_mask = _is_privileged(merged["role"], cfg)
    exc_rows = []
    for idx, row in merged.iterrows():
        is_priv = bool(priv_mask.loc[idx])
        sla_hrs = cfg.term_sla_hours_privileged if is_priv else cfg.term_sla_hours_standard
        term_dt = row["term_dt"]

        # 1. Post-termination successful logon (Critical)
        if pd.notna(row["logon_dt"]) and row["logon_dt"] > term_dt:
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "role": row["role"],
                    "termination_date": str(term_dt),
                    "iam_status": row["status"],
                    "disabled_at": str(row["disabled_dt"]) if pd.notna(row["disabled_dt"]) else "",
                    "last_logon_ts": str(row["logon_dt"]),
                    "exception_type": "Post-Termination Successful Logon",
                    "severity": "Critical",
                }
            )
            continue

        # 2. Still active past SLA or disabled late
        is_active = str(row["status"]).strip().lower() == "active"
        if is_active and (p_end - term_dt).total_seconds() / 3600.0 > sla_hrs:
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "role": row["role"],
                    "termination_date": str(term_dt),
                    "iam_status": row["status"],
                    "disabled_at": "",
                    "last_logon_ts": str(row["logon_dt"]) if pd.notna(row["logon_dt"]) else "",
                    "exception_type": f"Account Still Active Beyond {sla_hrs}h SLA",
                    "severity": "High",
                }
            )
        elif pd.notna(row["disabled_dt"]) and (row["disabled_dt"] - term_dt).total_seconds() / 3600.0 > sla_hrs:
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "role": row["role"],
                    "termination_date": str(term_dt),
                    "iam_status": row["status"],
                    "disabled_at": str(row["disabled_dt"]),
                    "last_logon_ts": str(row["logon_dt"]) if pd.notna(row["logon_dt"]) else "",
                    "exception_type": f"Revoked Late (>{sla_hrs}h Post-Termination)",
                    "severity": "High" if is_priv else "Medium",
                }
            )

    return _finalize("APD-02", "Access to Programs & Data", "Termination Revocation", len(merged), exc_rows)


def test_apd_03_dormant_and_uar(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    iam = tables["iam_users"].copy()
    auth = tables["auth_logs"].copy()
    uar = tables["uar_signoff"].copy()
    if iam.empty or (auth.empty and uar.empty):
        missing = [name for name, df in [("iam_users", iam), ("auth_logs", auth), ("uar_signoff", uar)] if df.empty]
        return _finalize(
            "APD-03",
            "Access to Programs & Data",
            "Dormant & Unreviewed Access",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    active = iam[iam["status"].str.strip().str.lower() == "active"].copy()
    # Operational filters: exclude break-glass, service accounts, and documented long-term leave
    active = active[~_is_true(active["break_glass_flag"]) & ~_is_true(active["on_leave_flag"])]
    active = active[~_is_service_account(active["user_id"], active["account_type"], cfg)].copy()

    p_end = pd.to_datetime(cfg.audit_period_end)
    if not auth.empty:
        auth_ok = auth[auth["status"].str.strip().str.lower().isin(["success", "ok", "0", "allowed"])].copy()
        auth_ok["logon_dt"] = pd.to_datetime(auth_ok["logon_ts"], errors="coerce")
        last_logon = auth_ok.groupby("user_id", as_index=False)["logon_dt"].max()
        active = active.merge(last_logon, on="user_id", how="left")
    else:
        active["logon_dt"] = pd.NaT

    priv_mask = _is_privileged(active["role"], cfg)
    uar_users = set(uar["user_id"].unique()) if not uar.empty else set()
    self_cert_users = set(uar[uar["reviewer_id"] == uar["user_id"]]["user_id"].unique()) if not uar.empty else set()

    exc_rows = []
    for idx, row in active.iterrows():
        is_priv = bool(priv_mask.loc[idx])
        uid = row["user_id"]

        if uid in self_cert_users:
            exc_rows.append(
                {
                    "user_id": uid,
                    "role": row["role"],
                    "last_logon_ts": str(row["logon_dt"]) if pd.notna(row["logon_dt"]) else "",
                    "days_inactive": "",
                    "exception_type": "Self-Certified in User Access Review",
                    "severity": "High",
                }
            )
        if is_priv and not uar.empty and uid not in uar_users:
            exc_rows.append(
                {
                    "user_id": uid,
                    "role": row["role"],
                    "last_logon_ts": str(row["logon_dt"]) if pd.notna(row["logon_dt"]) else "",
                    "days_inactive": "",
                    "exception_type": "Privileged Account Missing from UAR Sign-Off",
                    "severity": "High",
                }
            )

        if pd.notna(row["logon_dt"]):
            days_inactive = (p_end - row["logon_dt"]).days
            if days_inactive > cfg.dormant_days_threshold:
                exc_rows.append(
                    {
                        "user_id": uid,
                        "role": row["role"],
                        "last_logon_ts": str(row["logon_dt"]),
                        "days_inactive": days_inactive,
                        "exception_type": f"Dormant Account (>{cfg.dormant_days_threshold} Days Inactive)",
                        "severity": "High" if is_priv else "Medium",
                    }
                )

    return _finalize("APD-03", "Access to Programs & Data", "Dormant & Unreviewed Access", len(active), exc_rows)


def test_apd_04_privileged_and_shared(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    iam = tables["iam_users"].copy()
    auth = tables["auth_logs"].copy()
    if iam.empty:
        return _finalize(
            "APD-04",
            "Access to Programs & Data",
            "Privileged & Shared Accounts",
            0,
            [],
            "Data was not provided (iam_users).",
        )

    active = iam[iam["status"].str.strip().str.lower() == "active"].copy()
    priv_mask = _is_privileged(active["role"], cfg)
    it_depts = {d.lower() for d in cfg.it_departments}
    is_svc = _is_service_account(active["user_id"], active["account_type"], cfg)

    exc_rows = []
    # 1. Non-IT human user with privileged role
    non_it_priv = active[priv_mask & ~is_svc & ~active["department"].str.strip().str.lower().isin(it_depts)]
    for _, row in non_it_priv.iterrows():
        exc_rows.append(
            {
                "user_id": row["user_id"],
                "department": row["department"],
                "role": row["role"],
                "logon_type": "",
                "logon_ts": "",
                "exception_type": "Non-IT User Holding Privileged Role",
                "severity": "High",
            }
        )

    # 2. Interactive logon on shared/service account
    svc_ids = set(active[is_svc]["user_id"].unique())
    if not auth.empty and svc_ids:
        interactive_types = {t.lower() for t in cfg.interactive_logon_types}
        svc_auth = auth[
            auth["user_id"].isin(svc_ids)
            & auth["logon_type"].str.strip().str.lower().isin(interactive_types)
            & auth["status"].str.strip().str.lower().isin(["success", "ok", "0", "allowed"])
        ]
        for _, row in svc_auth.iterrows():
            exc_rows.append(
                {
                    "user_id": row["user_id"],
                    "department": "Service/Shared",
                    "role": "Service Account",
                    "logon_type": row["logon_type"],
                    "logon_ts": row["logon_ts"],
                    "exception_type": "Interactive Logon on Shared/Service Account",
                    "severity": "High",
                }
            )

    return _finalize("APD-04", "Access to Programs & Data", "Privileged & Shared Accounts", len(active), exc_rows)


def test_apd_05_sod(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    ent = tables["user_entitlements"].copy()
    rules = tables["sod_rules"].copy()
    mit = tables["sod_mitigations"].copy()
    missing = [name for name, df in [("user_entitlements", ent), ("sod_rules", rules)] if df.empty]
    if missing:
        return _finalize(
            "APD-05",
            "Access to Programs & Data",
            "Segregation of Duties (SoD)",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    user_ents = ent.groupby("user_id")["entitlement"].apply(set).to_dict()
    p_end = pd.to_datetime(cfg.audit_period_end)

    # Active approved mitigations
    mitigated_pairs = set()
    if not mit.empty:
        mit["exp_dt"] = pd.to_datetime(mit["expiry_date"], errors="coerce")
        valid_mit = mit[mit["exp_dt"].isna() | (mit["exp_dt"] >= p_end)]
        mitigated_pairs = set(zip(valid_mit["user_id"], valid_mit["rule_id"]))

    exc_rows = []
    for uid, ents in user_ents.items():
        for _, rule in rules.iterrows():
            if rule["entitlement_a"] in ents and rule["entitlement_b"] in ents:
                is_mitigated = (uid, rule["rule_id"]) in mitigated_pairs
                exc_rows.append(
                    {
                        "user_id": uid,
                        "rule_id": rule["rule_id"],
                        "entitlement_a": rule["entitlement_a"],
                        "entitlement_b": rule["entitlement_b"],
                        "description": rule["description"],
                        "mitigated": "Yes" if is_mitigated else "No",
                        "exception_type": "Mitigated SoD Conflict (Monitor)" if is_mitigated else "Unmitigated SoD Conflict",
                        "severity": "Low" if is_mitigated else (rule["severity"] or "High"),
                    }
                )

    return _finalize("APD-05", "Access to Programs & Data", "Segregation of Duties (SoD)", len(user_ents), exc_rows)


def test_cm_01_authorized_changes(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    deploys = tables["prod_deployments"].copy()
    tickets = tables["change_tickets"].copy()
    missing = [name for name, df in [("prod_deployments", deploys), ("change_tickets", tickets)] if df.empty]
    if missing:
        return _finalize(
            "CM-01",
            "Change Management",
            "Authorized Production Changes",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    deploys["deploy_dt"] = pd.to_datetime(deploys["deploy_ts"], errors="coerce")
    tickets["cab_dt"] = pd.to_datetime(tickets["cab_approved_at"], errors="coerce")
    merged = deploys.merge(tickets, on="change_id", how="left")

    exc_rows = []
    for _, row in merged.iterrows():
        is_std = str(row.get("change_type", "")).strip().lower() == "standard" and str(
            row.get("standard_catalog_id", "")
        ).strip() != ""
        if is_std:
            continue

        if pd.isna(row.get("status")) or str(row["change_id"]).strip() == "":
            exc_rows.append(
                {
                    "deploy_id": row["deploy_id"],
                    "system": row["system"],
                    "change_id": row["change_id"],
                    "deploy_ts": row["deploy_ts"],
                    "cab_approved_at": "",
                    "ticket_status": "MISSING",
                    "exception_type": "Production Deployment Without Change Ticket",
                    "severity": "Critical",
                }
            )
        elif str(row["status"]).strip().lower() not in ["approved", "closed", "implemented"]:
            exc_rows.append(
                {
                    "deploy_id": row["deploy_id"],
                    "system": row["system"],
                    "change_id": row["change_id"],
                    "deploy_ts": row["deploy_ts"],
                    "cab_approved_at": str(row["cab_approved_at"]),
                    "ticket_status": row["status"],
                    "exception_type": "Deployed With Unapproved Change Ticket",
                    "severity": "High",
                }
            )
        elif (
            str(row.get("change_type", "")).strip().lower() != "emergency"
            and pd.notna(row["cab_dt"])
            and pd.notna(row["deploy_dt"])
            and row["deploy_dt"] < row["cab_dt"]
        ):
            exc_rows.append(
                {
                    "deploy_id": row["deploy_id"],
                    "system": row["system"],
                    "change_id": row["change_id"],
                    "deploy_ts": row["deploy_ts"],
                    "cab_approved_at": str(row["cab_approved_at"]),
                    "ticket_status": row["status"],
                    "exception_type": "Deployed Prior to CAB Approval",
                    "severity": "High",
                }
            )

    return _finalize("CM-01", "Change Management", "Authorized Production Changes", len(deploys), exc_rows)


def test_cm_02_change_sod(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    deploys = tables["prod_deployments"].copy()
    tickets = tables["change_tickets"].copy()
    missing = [name for name, df in [("prod_deployments", deploys), ("change_tickets", tickets)] if df.empty]
    if missing:
        return _finalize(
            "CM-02",
            "Change Management",
            "Change Segregation of Duties",
            0,
            [],
            f"Data was not provided ({', '.join(missing)}).",
        )

    merged = deploys.merge(tickets, on="change_id", how="inner")
    cicd = {c.lower() for c in cfg.cicd_service_principals}

    exc_rows = []
    for _, row in merged.iterrows():
        dev = str(row["developer_id"]).strip().lower()
        app = str(row["approver_id"]).strip().lower()
        dep = str(row["deployer_id"]).strip().lower()
        merged_by = str(row["merged_by"]).strip().lower()

        # Operational filter: if deployer is a CI/CD service principal, trace to merged_by
        effective_deployer = merged_by if dep in cicd and merged_by else dep

        if dev and app and dev == app:
            exc_rows.append(
                {
                    "change_id": row["change_id"],
                    "deploy_id": row["deploy_id"],
                    "developer_id": row["developer_id"],
                    "approver_id": row["approver_id"],
                    "effective_deployer": effective_deployer,
                    "exception_type": "Developer Self-Approved Change",
                    "severity": "High",
                }
            )
        elif dev and effective_deployer and dev == effective_deployer:
            exc_rows.append(
                {
                    "change_id": row["change_id"],
                    "deploy_id": row["deploy_id"],
                    "developer_id": row["developer_id"],
                    "approver_id": row["approver_id"],
                    "effective_deployer": effective_deployer,
                    "exception_type": "Developer Self-Deployed to Production",
                    "severity": "High",
                }
            )

    return _finalize("CM-02", "Change Management", "Change Segregation of Duties", len(merged), exc_rows)


def test_cm_03_emergency_changes(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    tickets = tables["change_tickets"].copy()
    deploys = tables["prod_deployments"].copy()
    if tickets.empty:
        return _finalize(
            "CM-03",
            "Change Management",
            "Emergency Change Governance",
            0,
            [],
            "Data was not provided (change_tickets).",
        )

    emerg = tickets[tickets["change_type"].str.strip().str.lower() == "emergency"].copy()
    if not deploys.empty:
        dep_first = deploys.groupby("change_id", as_index=False)["deploy_ts"].min()
        emerg = emerg.merge(dep_first, on="change_id", how="left")
    else:
        emerg["deploy_ts"] = ""

    emerg["cab_dt"] = pd.to_datetime(emerg["cab_approved_at"], errors="coerce")
    emerg["dep_dt"] = pd.to_datetime(emerg["deploy_ts"], errors="coerce")

    exc_rows = []
    for _, row in emerg.iterrows():
        pir_ok = str(row["pir_completed"]).strip().lower() in ["true", "1", "yes", "y"]
        if pd.isna(row["cab_dt"]):
            exc_rows.append(
                {
                    "change_id": row["change_id"],
                    "deploy_ts": str(row["deploy_ts"]),
                    "cab_approved_at": "",
                    "pir_completed": row["pir_completed"],
                    "business_days_to_approve": "",
                    "exception_type": "Missing Retrospective CAB Approval",
                    "severity": "High",
                }
            )
            continue

        bdays = 0
        if pd.notna(row["dep_dt"]) and row["cab_dt"] > row["dep_dt"]:
            bdays = int(np.busday_count(row["dep_dt"].date(), row["cab_dt"].date()))

        if bdays > cfg.emergency_retro_approval_bdays:
            exc_rows.append(
                {
                    "change_id": row["change_id"],
                    "deploy_ts": str(row["deploy_ts"]),
                    "cab_approved_at": str(row["cab_approved_at"]),
                    "pir_completed": row["pir_completed"],
                    "business_days_to_approve": bdays,
                    "exception_type": f"Retrospective Approval Late (>{cfg.emergency_retro_approval_bdays} Business Days)",
                    "severity": "Medium",
                }
            )
        elif not pir_ok:
            exc_rows.append(
                {
                    "change_id": row["change_id"],
                    "deploy_ts": str(row["deploy_ts"]),
                    "cab_approved_at": str(row["cab_approved_at"]),
                    "pir_completed": row["pir_completed"],
                    "business_days_to_approve": bdays,
                    "exception_type": "Missing Post-Implementation Review (PIR)",
                    "severity": "Medium",
                }
            )

    return _finalize("CM-03", "Change Management", "Emergency Change Governance", len(emerg), exc_rows)


def test_co_01_operations(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> ControlResult:
    inc = tables["incidents"].copy()
    jobs = tables["batch_jobs"].copy()
    bkp = tables["backup_runs"].copy()
    if inc.empty and jobs.empty and bkp.empty:
        return _finalize(
            "CO-01",
            "Computer Operations",
            "Incidents, Batch Jobs & Backups",
            0,
            [],
            "Data was not provided (incidents, batch_jobs, backup_runs).",
        )

    bots = {b.lower() for b in cfg.automated_bot_users}
    exc_rows = []
    total_pop = len(inc) + len(jobs) + len(bkp)

    # 1. Incidents: P1/P2 SLA breaches & human self-closed tickets
    if not inc.empty:
        for _, row in inc.iterrows():
            prio = str(row["priority"]).strip().upper()
            made_sla = str(row["made_sla"]).strip().lower() in ["true", "1", "yes", "y"]
            opener = str(row["opened_by"]).strip().lower()
            closer = str(row["closed_by"]).strip().lower()

            if prio in ["P1", "P2", "1 - CRITICAL", "2 - HIGH", "1", "2"] and not made_sla:
                exc_rows.append(
                    {
                        "sub_domain": "Incident",
                        "record_id": row["incident_id"],
                        "event_ts": row["opened_at"],
                        "detail": f"Priority {row['priority']} breached SLA",
                        "exception_type": "High-Priority Incident SLA Breach",
                        "severity": "Medium",
                    }
                )
            if opener and closer and opener == closer and opener not in bots:
                exc_rows.append(
                    {
                        "sub_domain": "Incident",
                        "record_id": row["incident_id"],
                        "event_ts": row["closed_at"],
                        "detail": f"Opened and closed by {row['opened_by']}",
                        "exception_type": "Self-Closed Incident Ticket",
                        "severity": "Low",
                    }
                )

    # 2. Batch jobs: Failed without linked incident or rerun within SLA
    if not jobs.empty:
        jobs["run_dt"] = pd.to_datetime(jobs["run_ts"], errors="coerce")
        jobs["rerun_dt"] = pd.to_datetime(jobs["rerun_success_ts"], errors="coerce")
        failed_jobs = jobs[jobs["status"].str.strip().str.lower().isin(["failed", "aborted", "error"])]
        for _, row in failed_jobs.iterrows():
            has_inc = str(row["linked_incident_id"]).strip() != ""
            rerun_ok = (
                pd.notna(row["rerun_dt"])
                and pd.notna(row["run_dt"])
                and (row["rerun_dt"] - row["run_dt"]).total_seconds() / 3600.0 <= cfg.batch_rerun_sla_hours
            )
            if not has_inc and not rerun_ok:
                exc_rows.append(
                    {
                        "sub_domain": "Batch Job",
                        "record_id": row["job_id"],
                        "event_ts": row["run_ts"],
                        "detail": f"Job {row['job_name']} failed; no incident or timely rerun",
                        "exception_type": "Unresolved Batch Job Failure",
                        "severity": "High",
                    }
                )

    # 3. Backups: Failed exceeding RPO threshold without linked incident
    if not bkp.empty:
        bkp["run_dt"] = pd.to_datetime(bkp["run_ts"], errors="coerce")
        bkp["next_dt"] = pd.to_datetime(bkp["next_success_ts"], errors="coerce")
        failed_bkp = bkp[bkp["status"].str.strip().str.lower().isin(["failed", "missed", "error"])]
        for _, row in failed_bkp.iterrows():
            rpo_ok = (
                pd.notna(row["next_dt"])
                and pd.notna(row["run_dt"])
                and (row["next_dt"] - row["run_dt"]).total_seconds() / 3600.0 <= cfg.backup_rpo_hours
            )
            if not rpo_ok:
                exc_rows.append(
                    {
                        "sub_domain": "Backup",
                        "record_id": row["backup_id"],
                        "event_ts": row["run_ts"],
                        "detail": f"System {row['system']} backup failed/missed >{cfg.backup_rpo_hours}h RPO",
                        "exception_type": "Backup Failure Exceeding RPO",
                        "severity": "High",
                    }
                )

    return _finalize("CO-01", "Computer Operations", "Incidents, Batch Jobs & Backups", total_pop, exc_rows)


def run_all_controls(tables: Dict[str, pd.DataFrame], cfg: ITGCConfig) -> List[ControlResult]:
    specs = [
        ("APD-01", "Access to Programs & Data", "Provisioning Authorization", test_apd_01_provisioning),
        ("APD-02", "Access to Programs & Data", "Termination Revocation", test_apd_02_terminations),
        ("APD-03", "Access to Programs & Data", "Dormant & Unreviewed Access", test_apd_03_dormant_and_uar),
        ("APD-04", "Access to Programs & Data", "Privileged & Shared Accounts", test_apd_04_privileged_and_shared),
        ("APD-05", "Access to Programs & Data", "Segregation of Duties (SoD)", test_apd_05_sod),
        ("CM-01", "Change Management", "Authorized Production Changes", test_cm_01_authorized_changes),
        ("CM-02", "Change Management", "Change Segregation of Duties", test_cm_02_change_sod),
        ("CM-03", "Change Management", "Emergency Change Governance", test_cm_03_emergency_changes),
        ("CO-01", "Computer Operations", "Incidents, Batch Jobs & Backups", test_co_01_operations),
    ]
    results: List[ControlResult] = []
    for cid, dom, title, fn in specs:
        try:
            results.append(fn(tables, cfg))
        except Exception as exc:
            results.append(
                ControlResult(
                    control_id=cid,
                    domain=dom,
                    title=title,
                    population_size=0,
                    exception_count=0,
                    critical_count=0,
                    high_count=0,
                    medium_count=0,
                    low_count=0,
                    status="ERROR",
                    summary_note=f"Isolated control error: {type(exc).__name__}: {exc}",
                    exceptions_df=pd.DataFrame(),
                )
            )
    return results
