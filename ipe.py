"""Pre-flight Information Produced by Entity (IPE) validation and schema-drift quarantine."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
from pandas.errors import EmptyDataError

from config import CANONICAL_SCHEMAS

# Common enterprise export header aliases -> canonical column names
COLUMN_ALIASES: Dict[str, List[str]] = {
    "user_id": ["userid", "emp_id", "employee_id", "username", "user_name", "samaccountname", "login_id", "user"],
    "termination_date": ["term_date", "exit_date", "last_working_day", "separation_date", "end_date"],
    "hire_date": ["start_date", "join_date", "joining_date"],
    "logon_ts": ["timestamp", "event_time", "login_time", "logon_time", "date", "event_ts"],
    "created_at": ["created_date", "creation_date", "account_created", "create_ts"],
    "disabled_at": ["disabled_date", "revoked_at", "deactivated_at"],
    "incident_id": ["number", "ticket_number", "inc_id", "case_id"],
    "change_id": ["chg_id", "cr_number", "change_number", "rfc_id"],
    "deploy_ts": ["deployed_at", "release_ts", "commit_ts", "migration_ts"],
    "cab_approved_at": ["approved_at", "cab_date", "approval_ts"],
}


@dataclass
class IPERecord:
    table_name: str
    file_path: str
    status: str
    sha256: str
    row_count: int
    quarantined_rows: int
    missing_columns: str
    extra_columns: str
    date_min: str
    date_max: str
    null_key_rows: int
    notes: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _read_csv_resilient(path: Path) -> pd.DataFrame:
    """Read CSV safely across UTF-8 BOM, Windows-1252, and Latin-1 encodings without crashing on empty files."""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return pd.read_csv(path, dtype=str, encoding=enc, on_bad_lines="skip").fillna("")
        except UnicodeDecodeError:
            continue
        except EmptyDataError:
            return pd.DataFrame()
    return pd.DataFrame()


def load_and_validate_tables(
    data_dir: Path,
    date_columns_hint: Optional[Dict[str, str]] = None,
) -> Tuple[Dict[str, pd.DataFrame], List[IPERecord], pd.DataFrame]:
    """Load all canonical CSV tables from data_dir, run IPE checks, and quarantine malformed rows."""
    date_hints = date_columns_hint or {
        "hr_terminations": "termination_date",
        "iam_users": "created_at",
        "access_tickets": "approved_at",
        "auth_logs": "logon_ts",
        "uar_signoff": "reviewed_at",
        "change_tickets": "cab_approved_at",
        "prod_deployments": "deploy_ts",
        "incidents": "opened_at",
        "batch_jobs": "run_ts",
        "backup_runs": "run_ts",
    }

    tables: Dict[str, pd.DataFrame] = {}
    ipe_records: List[IPERecord] = []
    quarantine_frames: List[pd.DataFrame] = []

    for table_name, req_cols in CANONICAL_SCHEMAS.items():
        fpath = data_dir / f"{table_name}.csv"
        if not fpath.exists():
            tables[table_name] = pd.DataFrame(columns=req_cols)
            ipe_records.append(
                IPERecord(
                    table_name=table_name,
                    file_path=str(fpath.name),
                    status="NOT_PROVIDED",
                    sha256="",
                    row_count=0,
                    quarantined_rows=0,
                    missing_columns=", ".join(req_cols),
                    extra_columns="",
                    date_min="",
                    date_max="",
                    null_key_rows=0,
                    notes="Data was not provided.",
                )
            )
            continue

        file_hash = _sha256_file(fpath)
        raw_df = _read_csv_resilient(fpath)
        if raw_df.empty and len(raw_df.columns) == 0:
            tables[table_name] = pd.DataFrame(columns=req_cols)
            ipe_records.append(
                IPERecord(
                    table_name=table_name,
                    file_path=str(fpath.name),
                    status="NOT_PROVIDED",
                    sha256=file_hash,
                    row_count=0,
                    quarantined_rows=0,
                    missing_columns=", ".join(req_cols),
                    extra_columns="",
                    date_min="",
                    date_max="",
                    null_key_rows=0,
                    notes="Uploaded file was empty (0 bytes).",
                )
            )
            continue
        raw_df.columns = [c.strip() for c in raw_df.columns]

        # Self-healing header normalization & alias mapping
        healed_mappings: List[str] = []
        norm_lookup = {c.lower().replace(" ", "_").replace("-", "_"): c for c in raw_df.columns}
        rename_map: Dict[str, str] = {}
        for req in req_cols:
            if req in raw_df.columns:
                continue
            if req in norm_lookup:
                orig = norm_lookup[req]
                rename_map[orig] = req
                healed_mappings.append(f"{orig}->{req}")
                continue
            for alias in COLUMN_ALIASES.get(req, []):
                if alias in norm_lookup and norm_lookup[alias] not in rename_map:
                    orig = norm_lookup[alias]
                    rename_map[orig] = req
                    healed_mappings.append(f"{orig}->{req}")
                    break
        if rename_map:
            raw_df = raw_df.rename(columns=rename_map)

        missing = [c for c in req_cols if c not in raw_df.columns]
        extra = [c for c in raw_df.columns if c not in req_cols]

        # Ensure missing columns exist as empty strings so downstream controls never crash
        for col in missing:
            raw_df[col] = ""

        # Primary key is always the first canonical column
        pk_col = req_cols[0]
        null_key_mask = raw_df[pk_col].str.strip() == ""
        null_key_count = int(null_key_mask.sum())

        if null_key_count > 0:
            q_df = raw_df[null_key_mask].copy()
            q_df.insert(0, "source_table", table_name)
            q_df.insert(1, "quarantine_reason", f"Null primary key ({pk_col})")
            quarantine_frames.append(q_df)
            clean_df = raw_df[~null_key_mask].copy()
        else:
            clean_df = raw_df.copy()

        # Date coverage check
        dcol = date_hints.get(table_name)
        date_min, date_max = "", ""
        if dcol and dcol in clean_df.columns and len(clean_df) > 0:
            parsed = pd.to_datetime(clean_df[dcol], errors="coerce")
            valid_dates = parsed.dropna()
            if len(valid_dates) > 0:
                date_min = valid_dates.min().strftime("%Y-%m-%d")
                date_max = valid_dates.max().strftime("%Y-%m-%d")

        status = "PASS"
        notes = "Loaded cleanly."
        if missing:
            status = "SCHEMA_DRIFT"
            notes = f"Missing required columns padded as blank: {', '.join(missing)}"
        elif null_key_count > 0:
            status = "QUARANTINED_ROWS"
            notes = f"{null_key_count} rows quarantined due to blank {pk_col}."
        elif healed_mappings:
            status = "SELF_HEALED"
            notes = f"Auto-mapped columns: {', '.join(healed_mappings)}"

        tables[table_name] = clean_df
        ipe_records.append(
            IPERecord(
                table_name=table_name,
                file_path=str(fpath.name),
                status=status,
                sha256=file_hash,
                row_count=len(clean_df),
                quarantined_rows=null_key_count,
                missing_columns=", ".join(missing),
                extra_columns=", ".join(extra),
                date_min=date_min,
                date_max=date_max,
                null_key_rows=null_key_count,
                notes=notes,
            )
        )

    quarantine_df = (
        pd.concat(quarantine_frames, ignore_index=True)
        if quarantine_frames
        else pd.DataFrame(columns=["source_table", "quarantine_reason"])
    )
    return tables, ipe_records, quarantine_df
