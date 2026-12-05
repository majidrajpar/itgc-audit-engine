"""Multi-scale performance benchmark for the ITGC Audit Engine."""

import shutil
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from config import ITGCConfig  # noqa: E402
from controls import run_all_controls  # noqa: E402
from excel_report import generate_excel_report  # noqa: E402
from ipe import load_and_validate_tables  # noqa: E402


def bench_dir(label: str, ddir: Path, cfg: ITGCConfig) -> dict:
    t0 = time.perf_counter()
    tables, ipe_recs, q_df = load_and_validate_tables(ddir)
    t1 = time.perf_counter()
    results = run_all_controls(tables, cfg)
    t2 = time.perf_counter()
    out_p = Path(tempfile.gettempdir()) / f"bench_{label}.xlsx"
    generate_excel_report(out_p, results, ipe_recs, q_df, cfg)
    t3 = time.perf_counter()

    total_rows = sum(r.row_count for r in ipe_recs)
    total_exc = sum(r.exception_count for r in results)
    size_kb = out_p.stat().st_size / 1024
    out_p.unlink(missing_ok=True)
    return {
        "label": label,
        "rows": total_rows,
        "exceptions": total_exc,
        "ipe_ms": (t1 - t0) * 1000,
        "controls_ms": (t2 - t1) * 1000,
        "excel_ms": (t3 - t2) * 1000,
        "total_ms": (t3 - t0) * 1000,
        "size_kb": size_kb,
    }


def main() -> None:
    cfg = ITGCConfig()
    dirty_dir = BASE_DIR / "dirty_data"
    rows = [bench_dir("Dirty Baseline", dirty_dir, cfg)]

    # Scale up high-volume auth_logs realistically (10k and 50k events)
    for label, mult in [("Medium (~10k auth)", 1250), ("Large (~50k auth)", 6250)]:
        tmp = Path(tempfile.mkdtemp())
        try:
            for csv_f in dirty_dir.glob("*.csv"):
                df = pd.read_csv(csv_f, dtype=str).fillna("")
                if csv_f.stem == "auth_logs":
                    df = pd.concat([df] * mult, ignore_index=True)
                df.to_csv(tmp / csv_f.name, index=False)
            rows.append(bench_dir(label, tmp, cfg))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    for r in rows:
        print(
            f"{r['label']} | {r['rows']} | {r['exceptions']} | "
            f"{r['ipe_ms']:.1f} | {r['controls_ms']:.1f} | {r['excel_ms']:.1f} | "
            f"{r['total_ms']:.1f} | {r['size_kb']:.1f}"
        )


if __name__ == "__main__":
    main()
