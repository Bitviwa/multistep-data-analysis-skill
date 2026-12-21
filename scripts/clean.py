"""clean.py — deterministic, rule-driven cleaning with a full row ledger.

Every rule records what it did (rows/cells affected) so that no data is dropped
silently: duplicates are removed with an explicit rule, type mismatches and
missing values are counted, outliers are *flagged* (never deleted), and all of
this is written to rules_applied / row_ledger / anomalies.
"""
from __future__ import annotations

from pipeline_lib import (
    is_num, to_float, quantile, stdev, mean, median, pct, truncate,
)


def _is_missing(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def clean_table(columns, rows, types, data_dictionary=None, rules_override=None):
    rules_override = rules_override or {}
    anomalies = []
    ledger = []
    rules = []

    columns = list(columns)
    work_rows = [dict(r) for r in rows]
    n0 = len(work_rows)

    # ---- C0: input snapshot ------------------------------------------------
    ledger.append({"step": "C0", "action": "input_snapshot", "rows_before": n0,
                   "rows_after": n0, "rows_removed": 0, "cells_affected": 0,
                   "detail": "raw rows as ingested (values kept as strings)"})

    if n0 == 0 or not columns:
        rules.append({"id": "C0", "name": "empty_input", "applied": False,
                      "affected": 0, "detail": "no rows or columns to clean"})
        anomalies.append({"type": "empty_table", "severity": "high",
                          "detail": "input table has 0 rows or 0 columns",
                          "handling": "returned empty clean table; downstream analysis skipped"})
        return {
            "columns": columns, "rows": [], "dtypes": dict(types or {}),
            "row_ledger": ledger, "rules_applied": rules, "anomalies": anomalies,
            "quality": {"n_rows": 0, "n_cols": len(columns), "empty_table": True},
        }

    # ---- C1: column name hygiene -------------------------------------------
    renamed = {}
    for i, c in enumerate(columns):
        nc = str(c).strip()
        if nc != c:
            renamed[c] = nc
            columns[i] = nc
            for r in work_rows:
                if c in r and nc != c:
                    r[nc] = r.pop(c)
    rules.append({"id": "C1", "name": "column_name_strip", "applied": bool(renamed),
                  "affected": len(renamed), "detail": "trimmed whitespace in column names",
                  "renamed": renamed})
    ledger.append({"step": "C1", "action": "column_name_strip", "rows_before": len(work_rows),
                   "rows_after": len(work_rows), "rows_removed": 0, "cells_affected": 0,
                   "detail": "renamed=%d" % len(renamed)})

    # ---- C2: duplicate rows (keep first) -----------------------------------
    seen, deduped, dup_idx = set(), [], []
    for i, r in enumerate(work_rows):
        key = tuple("" if _is_missing(r.get(c)) else str(r.get(c)).strip() for c in columns)
        if key in seen:
            dup_idx.append(i)
            continue
        seen.add(key)
        deduped.append(r)
    removed_dup = len(work_rows) - len(deduped)
    rules.append({"id": "C2", "name": "drop_exact_duplicates", "applied": removed_dup > 0,
                  "affected": removed_dup,
                  "detail": "exact duplicate rows removed, keep='first'",
                  "params": {"keep": "first"}})
    ledger.append({"step": "C2", "action": "drop_exact_duplicates",
                   "rows_before": len(work_rows), "rows_after": len(deduped),
                   "rows_removed": removed_dup, "cells_affected": 0,
                   "detail": "removed %d duplicate rows" % removed_dup,
                   "sample_removed_row_indexes": dup_idx[:10]})
    if removed_dup:
        anomalies.append({"type": "duplicates_removed", "severity": "medium",
                          "detail": "%d exact duplicate rows removed (keep first)" % removed_dup,
                          "handling": "deduplicated; ledger records removed count and sample indexes"})
    work_rows = deduped
    n_after_dedup = len(work_rows)

    # ---- C3: type coercion ---------------------------------------------------
    coerced = {}
    type_mismatch = {}
    for c in columns:
        t = (types or {}).get(c, {}).get("type", "text")
        vals = [r.get(c) for r in work_rows]
        if t == "numeric":
            mism = 0
            for r in work_rows:
                v = r.get(c)
                if _is_missing(v):
                    r[c] = None
                    continue
                f = to_float(v)
                if f is None:
                    mism += 1
                    r[c] = None
                else:
                    r[c] = f
            coerced[c] = "numeric"
            type_mismatch[c] = mism
        elif t == "empty":
            for r in work_rows:
                r[c] = None
            coerced[c] = "empty"
        else:
            for r in work_rows:
                v = r.get(c)
                if _is_missing(v):
                    r[c] = None
                else:
                    r[c] = str(v).strip()
            coerced[c] = t
    total_mismatch = sum(type_mismatch.values())
    rules.append({"id": "C3", "name": "type_coercion", "applied": True,
                  "affected": total_mismatch,
                  "detail": "numeric columns coerced to float (non-numeric -> missing); "
                            "text trimmed; empty strings -> missing",
                  "type_mismatch": {k: v for k, v in type_mismatch.items() if v}})
    ledger.append({"step": "C3", "action": "type_coercion", "rows_before": n_after_dedup,
                   "rows_after": len(work_rows), "rows_removed": 0,
                   "cells_affected": total_mismatch,
                   "detail": "type mismatches coerced to missing: %d" % total_mismatch})
    if total_mismatch:
        anomalies.append({"type": "type_mismatch", "severity": "medium",
                          "detail": "%d non-numeric values found in numeric columns and set to missing"
                                    % total_mismatch,
                          "handling": "coerced to missing; original row count unchanged",
                          "columns": {k: v for k, v in type_mismatch.items() if v}})

    # ---- C4: missing values ----------------------------------------------------
    missing_stats = {}
    imputed = {}
    for c in columns:
        miss = sum(1 for r in work_rows if r.get(c) is None)
        ratio = miss / float(len(work_rows)) if work_rows else 0.0
        missing_stats[c] = {"missing": miss, "ratio": round(ratio, 4)}
        if miss == 0:
            continue
        if coerced.get(c) == "numeric" and ratio <= 0.05 and len(work_rows) >= 20:
            vals = [r.get(c) for r in work_rows if r.get(c) is not None]
            med = median(vals)
            if med is not None:
                for r in work_rows:
                    if r.get(c) is None:
                        r[c] = med
                imputed[c] = {"method": "median", "count": miss, "value": med}
        # else: keep missing, analysis uses complete cases per column
    rules.append({"id": "C4", "name": "missing_values", "applied": True,
                  "affected": sum(v["missing"] for v in missing_stats.values()),
                  "detail": "numeric columns with <=5% missing (n>=20) median-imputed; "
                            "all other missing values kept and reported (no silent drop)",
                  "missing": missing_stats, "imputed": imputed})
    ledger.append({"step": "C4", "action": "missing_values",
                   "rows_before": len(work_rows), "rows_after": len(work_rows),
                   "rows_removed": 0,
                   "cells_affected": sum(v["count"] for v in imputed.values()),
                   "detail": "imputed columns: %s" % (", ".join(imputed) if imputed else "none")})
    if imputed:
        anomalies.append({"type": "missing_values_imputed", "severity": "low",
                          "detail": "median imputation applied: " + ", ".join(
                              "%s(n=%d)" % (k, v["count"]) for k, v in imputed.items()),
                          "handling": "imputed values recorded in rules_applied.C4"})
    n_missing_cells = sum(v["missing"] for v in missing_stats.values())
    if n_missing_cells:
        anomalies.append({"type": "missing_values", "severity": "low",
                          "detail": "%d missing cells in %d columns" % (
                              n_missing_cells, sum(1 for v in missing_stats.values() if v["missing"])),
                          "handling": "reported; numeric <=5% median-imputed, others kept as missing",
                          "per_column": {k: v for k, v in missing_stats.items() if v["missing"]}})

    # ---- C5: outliers (IQR flag, never delete) ----------------------------------
    outlier_stats = {}
    for c in columns:
        if coerced.get(c) != "numeric":
            continue
        vals = [r.get(c) for r in work_rows if r.get(c) is not None]
        if len(vals) < 4:
            continue
        q1, q3 = quantile(vals, 0.25), quantile(vals, 0.75)
        if q1 is None or q3 is None:
            continue
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        below = sum(1 for v in vals if v < lo)
        above = sum(1 for v in vals if v > hi)
        constant = (iqr == 0) or (len(set(vals)) <= 1)
        outlier_stats[c] = {"q1": q1, "q3": q3, "iqr": iqr, "lower": lo, "upper": hi,
                            "below": below, "above": above, "flagged": below + above,
                            "constant": bool(constant)}
    flagged_total = sum(v["flagged"] for v in outlier_stats.values())
    const_cols = [c for c, v in outlier_stats.items() if v["constant"]]
    rules.append({"id": "C5", "name": "outlier_flag_iqr", "applied": True,
                  "affected": flagged_total,
                  "detail": "IQR rule (Q1-1.5*IQR, Q3+1.5*IQR) flags outliers; values are "
                            "kept (not deleted) and counted per column",
                  "outliers": outlier_stats})
    ledger.append({"step": "C5", "action": "outlier_flag_iqr", "rows_before": len(work_rows),
                   "rows_after": len(work_rows), "rows_removed": 0,
                   "cells_affected": flagged_total,
                   "detail": "flagged %d outlier cells (kept in data)" % flagged_total})
    if flagged_total:
        anomalies.append({"type": "outliers_flagged", "severity": "low",
                          "detail": "%d outlier cells flagged by IQR rule (not deleted)"
                                    % flagged_total,
                          "handling": "kept; flagged counts per column in rules_applied.C5",
                          "per_column": {k: v["flagged"] for k, v in outlier_stats.items() if v["flagged"]}})
    if const_cols:
        anomalies.append({"type": "constant_columns", "severity": "low",
                          "detail": "constant columns (zero variance): " + ", ".join(const_cols),
                          "handling": "kept but excluded from correlation/tests"})

    # ---- C6: empty columns -------------------------------------------------------
    empty_cols = [c for c in columns if all(r.get(c) is None for r in work_rows)]
    if empty_cols:
        rules.append({"id": "C6", "name": "empty_columns", "applied": True,
                      "affected": len(empty_cols),
                      "detail": "all-missing columns: " + ", ".join(empty_cols)})
        anomalies.append({"type": "empty_columns", "severity": "medium",
                          "detail": "all-missing columns: " + ", ".join(empty_cols),
                          "handling": "kept in table; excluded from analysis"})

    # ---- final ledger row -----------------------------------------------------------
    ledger.append({"step": "C7", "action": "final", "rows_before": n0,
                   "rows_after": len(work_rows), "rows_removed": n0 - len(work_rows),
                   "cells_affected": 0,
                   "detail": "clean table: %d rows x %d cols" % (len(work_rows), len(columns))})

    dtypes = {c: coerced.get(c, "text") for c in columns}
    quality = {
        "n_rows": len(work_rows),
        "n_cols": len(columns),
        "rows_removed_as_duplicates": removed_dup,
        "missing_cells": n_missing_cells,
        "missing_ratio": round(n_missing_cells / float(max(1, len(work_rows) * len(columns))), 4),
        "imputed_columns": {k: v["count"] for k, v in imputed.items()},
        "type_mismatches": total_mismatch,
        "outlier_cells_flagged": flagged_total,
        "constant_columns": const_cols,
        "empty_columns": empty_cols,
    }
    return {
        "columns": columns,
        "rows": work_rows,
        "dtypes": dtypes,
        "row_ledger": ledger,
        "rules_applied": rules,
        "anomalies": anomalies,
        "quality": quality,
        "outlier_stats": outlier_stats,
        "missing_stats": missing_stats,
    }
