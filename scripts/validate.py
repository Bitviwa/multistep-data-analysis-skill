"""validate.py — independent recomputation, contract check, volume check and status gating."""
from __future__ import annotations

import os

from pipeline_lib import HAS_SCIPY, sps, pearson, mean, sha256_file, list_files, norm_key
import contract as contract_mod


def _close(a, b, rel=1e-4):
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= rel * max(1.0, abs(float(b)))
    except Exception:
        return False


def recompute(result, rows, columns, dtypes):
    """Re-derive key numbers from the clean table and compare with result.json."""
    stats = result.get("stats") or {}
    items = []

    # 1) row count
    q = ((result.get("cleaning") or {}).get("quality") or {})
    items.append({"name": "clean_row_count", "expected": q.get("n_rows"), "recomputed": len(rows),
                  "ok": q.get("n_rows") == len(rows)})

    # 2) means of numeric columns
    desc = ((stats.get("descriptive") or {}).get("numeric") or {})
    for c in columns[:20]:
        if dtypes.get(c) != "numeric" or c not in desc:
            continue
        xs = [r.get(c) for r in rows if r.get(c) is not None]
        if not xs:
            continue
        m = sum(xs) / len(xs)
        rep = desc[c].get("mean")
        items.append({"name": "mean:%s" % c, "expected": rep, "recomputed": round(m, 6),
                      "ok": _close(m, rep, 1e-4)})

    # 3) first few test statistics recomputed with scipy
    tests = stats.get("tests") or []
    if HAS_SCIPY:
        for t in tests[:3]:
            name = t.get("test")
            f, tgt = t.get("feature"), t.get("target")
            if name in (None, "failed", "unavailable_no_scipy") or not f or not tgt:
                continue
            groups = {}
            for r in rows:
                g, v = r.get(tgt), r.get(f)
                if g is None or v is None:
                    continue
                groups.setdefault(str(g), []).append(v)
            labels = sorted(groups.keys())
            gs = [groups[k] for k in labels]
            if len(gs) < 2 or any(len(g) < 3 for g in gs):
                continue
            try:
                if name == "student_t":
                    stat, _ = sps.ttest_ind(gs[0], gs[1], equal_var=True)
                elif name == "welch_t":
                    stat, _ = sps.ttest_ind(gs[0], gs[1], equal_var=False)
                elif name == "mann_whitney_u":
                    stat, _ = sps.mannwhitneyu(gs[0], gs[1], alternative="two-sided")
                elif name == "oneway_anova":
                    stat, _ = sps.f_oneway(*gs)
                elif name == "kruskal_wallis":
                    stat, _ = sps.kruskal(*gs)
                else:
                    continue
                items.append({"name": "test_stat:%s" % f, "expected": t.get("statistic"),
                              "recomputed": round(float(stat), 6),
                              "ok": _close(stat, t.get("statistic"), 1e-3)})
            except Exception as e:
                items.append({"name": "test_stat:%s" % f, "expected": t.get("statistic"),
                              "recomputed": None, "ok": False, "error": str(e)})

    # 4) first correlation pair
    corr = stats.get("correlations") or {}
    pairs = corr.get("top_pairs") or []
    if pairs and corr.get("matrix"):
        p = pairs[0]
        a, b = p["a"], p["b"]
        r = pearson([x.get(a) for x in rows], [x.get(b) for x in rows])
        rep = corr["matrix"].get(a, {}).get(b)
        items.append({"name": "corr:%s~%s" % (a, b), "expected": rep,
                      "recomputed": round(r, 4) if r is not None else None,
                      "ok": _close(r, rep, 1e-3)})

    passed_count = sum(1 for it in items if it.get("ok"))
    mismatches = [it for it in items if not it.get("ok")]
    return {
        "checked": len(items),
        "passed_count": passed_count,
        "passed": len(mismatches) == 0,
        "mismatches": mismatches[:10],
        "items": items[:40],
        "tolerance": "1e-4 relative (means), 1e-3 relative (statistics/correlations)",
        "method": "recomputed independently from clean_table.csv and compared with result.json",
    }


def volume(out_dir, text_limit=300000, file_limit=40):
    files = list_files(out_dir)
    total, text_bytes, n_text = 0, 0, 0
    for f in files:
        try:
            sz = os.path.getsize(f)
        except OSError:
            continue
        total += sz
        if os.path.splitext(f)[1].lower() in (".json", ".md", ".csv", ".txt", ".jsonl", ".py", ".yaml", ".yml"):
            text_bytes += sz
            n_text += 1
    return {"files": len(files), "text_files": n_text, "text_bytes": text_bytes,
            "total_bytes": total, "text_limit": text_limit, "file_limit": file_limit,
            "within_limits": (text_bytes <= text_limit and len(files) <= file_limit)}


def apply_validation(result, contract, out_dir, rows, columns, dtypes):
    """Attach recompute + contract + volume checks; downgrade status on failure."""
    rec = recompute(result, rows, columns, dtypes)
    result["recompute"] = rec
    cchk = contract_mod.check_contract(result, contract)
    result["contract_check"] = cchk
    vol = volume(out_dir)

    checks = result.setdefault("checks", [])
    checks.append({
        "id": "validate_recompute", "checkpoint": "code_run_and_recompute",
        "status": "pass" if rec["passed"] else "warn",
        "detail": "recompute %d/%d passed (tolerance 1e-4/1e-3)" % (rec["passed_count"], rec["checked"]),
        "evidence": "result.json:recompute",
    })
    checks.append({
        "id": "validate_contract", "checkpoint": "output_contract",
        "status": "pass" if cchk["complete"] else ("warn" if cchk["satisfied"] else "fail"),
        "detail": "required=%d present=%d missing=%d null=%d"
                  % (len(cchk["required"]), len(cchk["present"]), len(cchk["missing"]), len(cchk["null_fields"])),
        "evidence": "result.json:contract_check",
    })
    checks.append({
        "id": "validate_volume", "checkpoint": "artifact_volume",
        "status": "pass" if vol["within_limits"] else "warn",
        "detail": "files=%d text_bytes=%d total_bytes=%d" % (vol["files"], vol["text_bytes"], vol["total_bytes"]),
        "evidence": "manifest.json",
    })
    result["artifact_volume"] = vol

    status = result.get("status", "success")
    if status == "success":
        if not rec["passed"] or not cchk["satisfied"]:
            result["status"] = "partial"
            result.setdefault("limits", []).append(
                "status downgraded to partial: recompute=%s contract_satisfied=%s"
                % (rec["passed"], cchk["satisfied"]))
    return result
