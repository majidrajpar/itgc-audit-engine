# ITGC Audit Engine

Local-first automated testing engine and Excel workpaper generator for IT General Controls (ITGC). Upload available CSV extracts by domain in the web workbench, run 100% population tests across 9 core controls, and download a board-ready `.xlsx` workpaper with IPE integrity logs and 4 native charts.

Any input CSV not uploaded is excluded from testing and documented as `NOT_TESTED — Data was not provided` in both the UI and the Excel workpaper.

## Quick Start (Docker)

Windows (starts container and opens browser automatically):
```powershell
.\start.ps1
```

macOS / Linux:
```bash
bash start.sh
```

Or run Docker Compose directly:
```bash
docker compose up --build
```
Then open `http://localhost:8000`.

## Quick Start (Local Python)

```powershell
pip install -r requirements.txt
uvicorn api:app --host 127.0.0.1 --port 8000
```

CLI mode (without the web UI):
```powershell
python run_itgc.py --data-dir ./sample_data --out ./output/ITGC_Workpaper.xlsx --generate-sample
```

## ITGC Scope (9 Controls)

| Control | Domain | Automated 100% Population Test | Operational-Reality Guards |
|---|---|---|---|
| APD-01 | Access to Programs & Data | Accounts created without an approved ticket, or approved after creation | Excludes allowlisted service accounts and pre-period accounts |
| APD-02 | Access to Programs & Data | Post-termination successful logons (Critical) and revocations exceeding 24h/48h SLA | Handles rehires (latest hire/term pair) and excludes garden-leave flags |
| APD-03 | Access to Programs & Data | Dormant accounts (>90 days), missing privileged UAR sign-offs, self-certification | Excludes break-glass accounts, service accounts, and documented long-term leave |
| APD-04 | Access to Programs & Data | Non-IT users holding privileged roles; interactive logons on shared/service accounts | Separates interactive logons (RDP/SSH/VPN/SSO) from automated API/batch auth |
| APD-05 | Access to Programs & Data | Conflicting user entitlements matched against `sod_rules.csv` | Cross-checks `sod_mitigations.csv` to downgrade active mitigated risks to Low |
| CM-01 | Change Management | Production deployments with no ticket, unapproved ticket, or deployed prior to CAB approval | Excludes pre-approved Standard changes matched to `standard_catalog_id` |
| CM-02 | Change Management | Developer self-approval or self-deployment to production | Traces CI/CD service principals (`github-actions`, `svc_cicd`, etc.) back to `merged_by` |
| CM-03 | Change Management | Emergency changes missing retrospective CAB approval (>5 business days) or PIR | Counts business days, not calendar days |
| CO-01 | Computer Operations | P1/P2 SLA breaches, human self-closed incidents, unresolved batch failures, backup RPO breaches | Excludes automated monitoring bots (`datadog_bot`, `bot_monitor`) and timely batch reruns |

## Excel Workpaper Output

Generated workbooks include:
- `Executive_Summary`: White-canvas board summary with KPI metrics, domain rollup, and 4 native Excel charts (Control Rating Breakdown, Exceptions by Severity, Exceptions by ITGC Domain, Exceptions by Control).
- `Control_Matrix`: Population counts, exception rates, severity splits, calculated ratings, and live internal hyperlinks to each exception tab.
- `IPE_Check` & `Quarantined_Rows`: 16-char SHA-256 file hashes, date-range coverage, auto-healed column mappings, schema-drift flags, and quarantined blank-key rows.
- `Exc_<ControlID>`: Row-level exception evidence with frozen headers, auto-filters, conditional severity formatting, and blank `Management_Response`, `Owner`, and `Target_Remediation_Date` columns.

## Stability, Self-Healing & Security

- Encoding resilience: reads UTF-8 BOM (`utf-8-sig`), `cp1252`, and `latin-1` exports safely and handles 0-byte files without crashing.
- Schema-drift self-healing: normalizes headers and auto-maps common enterprise aliases (`employee_id`/`samaccountname` -> `user_id`, `term_date` -> `termination_date`, `number` -> `incident_id`, `cr_number` -> `change_id`), logging all healed mappings in `IPE_Check`.
- Per-control fault isolation: an unexpected error in one control is isolated as `ERROR` without aborting the remaining controls or the workbook.
- Excel formula injection defense: neutralizes leading `=`, `+`, `-`, `@` characters and strips illegal XML control characters before writing cells.
- Localhost-only posture: designed for local execution on `127.0.0.1` / `localhost`. Do not expose port `8000` directly to the public internet without an authenticating reverse proxy and TLS. Raw uploaded CSVs are deleted immediately after workpaper generation, and `output/runs/` auto-prunes to the latest 10 runs / 24 hours.

## Verification & Benchmarks

Run the 50-hypothesis dirty-data verification suite and multi-scale benchmark:
```powershell
python test_50_hypotheses.py
python benchmark.py
```

| Dataset Scale | Valid Rows | Exceptions Flagged | IPE Load (ms) | 9 Controls (ms) | Excel + 4 Charts (ms) | Total E2E (ms) | Output `.xlsx` (KB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dirty Baseline | 49 | 20 | 86.3 | 144.5 | 130.8 | 361.6 | 23.3 |
| Medium (~10k auth) | 10,041 | 1,269 | 66.4 | 276.4 | 1,092.6 | 1,435.4 | 65.3 |
| Large (~50k auth) | 50,041 | 6,269 | 138.3 | 929.1 | 5,376.5 | 6,443.8 | 231.5 |

## Kaggle Adapter (Optional)

Map public Kaggle datasets (CERT Insider Threat r4.2 or ServiceNow Incident Management Event Log) into canonical CSVs using the Kaggle CLI:
```powershell
python kaggle_adapter.py --source cert
python kaggle_adapter.py --source servicenow
```

## Author

**Majid Mumtaz** — CIA, ACA (ICAEW), FCCA, GRCP, GRCA, COSO ERM  
[LinkedIn](https://www.linkedin.com/in/majid-m-4b097118/) | [Portfolio & Audit Tools](https://majidrajpar.github.io/portfolio_my)

## License

MIT. See [LICENSE](LICENSE).
