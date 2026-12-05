"""Kaggle CLI adapter: downloads supported Kaggle datasets and maps them to canonical ITGC CSVs."""

import argparse
import subprocess
from pathlib import Path

import pandas as pd


def _run_kaggle_download(dataset_slug: str, dest: Path, is_competition: bool = False) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    cmd = (
        ["kaggle", "competitions", "download", "-c", dataset_slug, "-p", str(dest), "--unzip"]
        if is_competition
        else ["kaggle", "datasets", "download", "-d", dataset_slug, "-p", str(dest), "--unzip"]
    )
    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def adapt_cert_r42(raw_dir: Path, out_dir: Path, max_auth_rows: int = 100000) -> None:
    """Map CERT Insider Threat r4.2 (LDAP/*.csv + logon.csv) to iam_users, hr_terminations, auth_logs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ldap_dir = raw_dir / "LDAP"
    if not ldap_dir.exists():
        # Handle nested folder if unzipped into a subfolder
        candidates = list(raw_dir.rglob("LDAP"))
        if not candidates:
            raise FileNotFoundError(f"LDAP folder not found under {raw_dir}")
        ldap_dir = candidates[0]

    ldap_files = sorted(ldap_dir.glob("*.csv"))
    if not ldap_files:
        raise FileNotFoundError(f"No LDAP CSV snapshots found in {ldap_dir}")

    # Track first/last seen month per user to infer active vs. terminated population
    first_seen = {}
    last_seen = {}
    latest_meta = {}
    for f in ldap_files:
        month_str = f.stem  # e.g., 2010-01
        df = pd.read_csv(f, dtype=str).fillna("")
        for _, row in df.iterrows():
            uid = row.get("user_id", "").strip()
            if not uid:
                continue
            if uid not in first_seen:
                first_seen[uid] = f"{month_str}-01"
            last_seen[uid] = f"{month_str}-28"
            latest_meta[uid] = {
                "role": row.get("role", "Standard"),
                "department": row.get("department", row.get("functional_unit", "Unknown")),
            }

    final_month = f"{ldap_files[-1].stem}-28"
    iam_rows = []
    term_rows = []
    for uid, meta in latest_meta.items():
        is_terminated = last_seen[uid] < final_month
        iam_rows.append(
            {
                "user_id": uid,
                "account_type": "human",
                "status": "Active",  # Test whether terminated users remain active / log in
                "department": meta["department"],
                "role": meta["role"],
                "created_at": f"{first_seen[uid]} 09:00:00",
                "disabled_at": "",
                "on_leave_flag": "False",
                "break_glass_flag": "False",
            }
        )
        if is_terminated:
            term_rows.append(
                {
                    "user_id": uid,
                    "hire_date": first_seen[uid],
                    "termination_date": last_seen[uid],
                    "department": meta["department"],
                    "garden_leave_flag": "False",
                }
            )

    pd.DataFrame(iam_rows).to_csv(out_dir / "iam_users.csv", index=False)
    pd.DataFrame(term_rows).to_csv(out_dir / "hr_terminations.csv", index=False)
    print(f"Wrote iam_users.csv ({len(iam_rows)} rows) and hr_terminations.csv ({len(term_rows)} rows).")

    logon_candidates = list(raw_dir.rglob("logon.csv"))
    if logon_candidates:
        logon_df = pd.read_csv(logon_candidates[0], nrows=max_auth_rows, dtype=str).fillna("")
        auth_out = pd.DataFrame(
            {
                "event_id": logon_df.get("id", pd.Series(range(len(logon_df)))),
                "user_id": logon_df.get("user", ""),
                "logon_ts": logon_df.get("date", ""),
                "logon_type": "Interactive",
                "status": "Success",
                "src_host": logon_df.get("pc", ""),
                "dst_host": "DC-01",
            }
        )
        auth_out.to_csv(out_dir / "auth_logs.csv", index=False)
        print(f"Wrote auth_logs.csv ({len(auth_out)} rows).")


def adapt_servicenow_incidents(raw_dir: Path, out_dir: Path) -> None:
    """Map ServiceNow Incident Management Process Enriched Event Log to canonical incidents.csv."""
    out_dir.mkdir(parents=True, exist_ok=True)
    csvs = list(raw_dir.rglob("*.csv"))
    if not csvs:
        raise FileNotFoundError(f"No CSV found under {raw_dir}")

    df = pd.read_csv(csvs[0], dtype=str).fillna("")
    # Keep latest state per incident number
    if "number" in df.columns:
        df = df.drop_duplicates(subset=["number"], keep="last")

    out = pd.DataFrame(
        {
            "incident_id": df.get("number", ""),
            "priority": df.get("priority", ""),
            "opened_by": df.get("opened_by", ""),
            "resolved_by": df.get("resolved_by", ""),
            "closed_by": df.get("closed_by", ""),
            "opened_at": df.get("opened_at", ""),
            "closed_at": df.get("closed_at", ""),
            "made_sla": df.get("made_sla", "true"),
            "problem_id": df.get("problem_id", ""),
        }
    )
    out.to_csv(out_dir / "incidents.csv", index=False)
    print(f"Wrote incidents.csv ({len(out)} rows).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and adapt Kaggle datasets for ITGC Audit Engine.")
    parser.add_argument("--source", choices=["cert", "servicenow"], required=True, help="Dataset adapter to run.")
    parser.add_argument("--slug", default="", help="Optional Kaggle dataset slug override.")
    parser.add_argument("--raw-dir", type=Path, default=Path("kaggle_raw"), help="Directory for raw Kaggle downloads.")
    parser.add_argument("--out-dir", type=Path, default=Path("kaggle_ready"), help="Output directory for canonical CSVs.")
    parser.add_argument("--skip-download", action="store_true", help="Skip kaggle CLI download and adapt local raw-dir.")
    args = parser.parse_args()

    if args.source == "cert":
        slug = args.slug or "nitinrajput/cert-insider-threat-dataset-release-42"
        target_raw = args.raw_dir / "cert"
        if not args.skip_download:
            _run_kaggle_download(slug, target_raw)
        adapt_cert_r42(target_raw, args.out_dir)
    elif args.source == "servicenow":
        slug = args.slug or "vipulshinde/incident-response-log"
        target_raw = args.raw_dir / "servicenow"
        if not args.skip_download:
            _run_kaggle_download(slug, target_raw)
        adapt_servicenow_incidents(target_raw, args.out_dir)


if __name__ == "__main__":
    main()
