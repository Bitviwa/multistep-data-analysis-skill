"""stats.py — descriptive statistics, assumption checks, hypothesis tests, regression and a baseline classifier.

All numbers are computed deterministically from the clean table. Statistical test
selection is explicit and recorded in method_rationale; assumptions are checked
and reported; p-values are BH-corrected across feature families.
"""
from __future__ import annotations

import math
import re

from pipeline_lib import (
    HAS_SCIPY, HAS_SKLEARN, sps, sklearn, is_num, to_float, mean, median, stdev,
    quantile, skewness, kurtosis, pearson, spearman, ols_fit, norm_key, truncate, fmt_num,
)

TARGET_HINTS = {"target", "label", "class", "species", "outcome", "response", "grade",
                "quality", "diagnosis", "result", "y"}
TARGET_TOKENS = {"strength", "score", "price", "value", "rate", "level", "amount", "count",
                 "output", "index", "measure", "compressive", "response", "target"}
GROUP_HINTS = {"group", "category", "type", "species", "class", "label", "treatment",
               "arm", "cohort", "cluster"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def bh_correction(pvals):
    """Benjamini-Hochberg adjusted p-values (same order as input)."""
    n = len(pvals)
    if n == 0:
        return []
    indexed = sorted([(p, i) for i, p in enumerate(pvals) if p is not None])
    adj = [None] * n
    prev = 1.0
    m = len(indexed)
    for rank in range(m, 0, -1):
        p, i = indexed[rank - 1]
        q = min(prev, p * m / rank)
        adj[i] = min(1.0, q)
        prev = q
    return adj


def _non_null(rows, c):
    return [r.get(c) for r in rows if r.get(c) is not None]


def _group_values(rows, feature, target):
    groups = {}
    for r in rows:
        g = r.get(target)
        v = r.get(feature)
        if g is None or v is None:
            continue
        groups.setdefault(str(g), []).append(v)
    return groups


def _shapiro(vals):
    if not HAS_SCIPY or len(vals) < 3 or len(vals) > 5000:
        return None
    try:
        w, p = sps.shapiro(vals)
        return {"W": round(float(w), 6), "p": round(float(p), 6)}
    except Exception:
        return None


def _levene(groups):
    if not HAS_SCIPY or len(groups) < 2:
        return None
    try:
        stat, p = sps.levene(*groups, center="median")
        return {"stat": round(float(stat), 6), "p": round(float(p), 6)}
    except Exception:
        return None


def _cohens_d(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    s1, s2 = stdev(a), stdev(b)
    if s1 is None or s2 is None:
        return None
    pooled = math.sqrt(((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / (n1 + n2 - 2))
    if pooled == 0:
        return None
    return (mean(a) - mean(b)) / pooled


def _eta_sq_anova(groups):
    allv = [v for g in groups for v in g]
    grand = mean(allv)
    ssb = sum(len(g) * (mean(g) - grand) ** 2 for g in groups if g)
    sst = sum((v - grand) ** 2 for v in allv)
    return ssb / sst if sst > 0 else None


def _epsilon_sq_kruskal(h, k, n):
    if n <= k or h is None:
        return None
    return max(0.0, min(1.0, (h - k + 1) / float(n - k)))


# ---------------------------------------------------------------------------
# target detection
# ---------------------------------------------------------------------------
def detect_target(columns, dtypes, data_dictionary, task_text):
    """Return (target_col, target_kind, reason) or (None, None, reason)."""
    ttext = norm_key(task_text or "")
    scored = []
    for i, c in enumerate(columns):
        nk = norm_key(c)
        tokens = [t for t in nk.split("_") if len(t) >= 3]
        t = dtypes.get(c, "text")
        if t in ("empty",):
            continue
        role = (data_dictionary or {}).get(c, {}).get("role", "")
        score, why = 0, []
        if role == "target":
            score += 5
            why.append("dictionary role=target")
        elif role == "target_candidate":
            score += 3
            why.append("name hint")
        if nk in TARGET_HINTS:
            score += 2
            why.append("exact name hint")
        elif any(tok in TARGET_HINTS for tok in tokens):
            score += 2
            why.append("token name hint")
        elif any(tok in TARGET_TOKENS for tok in tokens):
            score += 1
            why.append("secondary token hint")
        matched = False
        if ttext and nk and nk in ttext:
            score += 1
            matched = True
            why.append("mentioned in task text")
        elif ttext and any(len(tok) >= 4 and tok in ttext for tok in tokens):
            score += 1
            matched = True
            why.append("column token mentioned in task text")
        if matched and re.search(
            r"(predict|target|label|classif|regress|预测|目标|分类|回归|因变量)[^.]{0,80}" + re.escape(nk[:24]), ttext
        ):
            score += 3
            why.append("task text points at it")
        # UCI convention: target is often the last column -> tiny tie-break
        if i == len(columns) - 1:
            score += 0.5
        scored.append((score, c, t, why))
    scored.sort(key=lambda x: (-x[0], -columns.index(x[1])))
    if scored and scored[0][0] >= 1:
        score, col, t, why = scored[0]
        if t == "numeric":
            uniq = (data_dictionary or {}).get(col, {}).get("unique")
            if uniq is not None and 2 <= uniq <= 10:
                return col, "categorical", "; ".join(why + ["numeric-coded classes (%d unique) -> categorical" % uniq])
            # numeric target: accept if it has a name/token hint or the task text points at it
            if score < 2:
                # weak signal: allow only if it is the last column and has a secondary hint
                if not any("secondary token hint" in w or "token name hint" in w or "exact name hint" in w for w in why):
                    return None, None, "no target heuristic matched strongly enough"
            return col, "numeric", "; ".join(why)
        return col, "categorical", "; ".join(why)

    # ---- fallback for headerless tables (col_1..col_n): UCI-style heuristics ----
    dd = data_dictionary or {}
    cat_cols = [c for c in columns if dtypes.get(c) in ("categorical", "text")
                and 2 <= (dd.get(c, {}).get("unique") or 0) <= 10]
    if len(cat_cols) == 1:
        return cat_cols[0], "categorical", "headerless fallback: single categorical column"
    if len(cat_cols) > 1:
        return None, None, "headerless fallback: multiple categorical columns, ambiguous"
    coded = [c for c in columns if dtypes.get(c) == "numeric"
             and 2 <= (dd.get(c, {}).get("unique") or 0) <= 10
             and c in (columns[0], columns[-1])]
    if len(coded) == 1:
        return coded[0], "categorical", "headerless fallback: numeric-coded class at first/last column"
    return None, None, "no column passed the target heuristic"


# ---------------------------------------------------------------------------
# descriptive statistics
# ---------------------------------------------------------------------------
def describe(columns, rows, dtypes):
    num, cat = {}, {}
    for c in columns:
        t = dtypes.get(c, "text")
        vals = [r.get(c) for r in rows]
        if t == "numeric":
            xs = [v for v in vals if v is not None]
            if not xs:
                continue
            num[c] = {
                "n": len(xs), "missing": len(vals) - len(xs),
                "mean": round(mean(xs), 6), "std": round(stdev(xs), 6) if stdev(xs) is not None else None,
                "min": min(xs), "q1": quantile(xs, 0.25), "median": median(xs),
                "q3": quantile(xs, 0.75), "max": max(xs),
                "skew": round(skewness(xs), 4) if skewness(xs) is not None else None,
                "kurtosis": round(kurtosis(xs), 4) if kurtosis(xs) is not None else None,
                "unique": len(set(xs)),
            }
        elif t in ("categorical", "text"):
            xs = [str(v) for v in vals if v is not None]
            if not xs:
                continue
            counts = {}
            for v in xs:
                counts[v] = counts.get(v, 0) + 1
            top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            cat[c] = {
                "n": len(xs), "missing": len(vals) - len(xs),
                "unique": len(counts),
                "top": top[0][0] if top else None,
                "top_count": top[0][1] if top else None,
                "counts": {k: v for k, v in top[:10]},
            }
    return {"numeric": num, "categorical": cat}


# ---------------------------------------------------------------------------
# group comparison tests
# ---------------------------------------------------------------------------
def group_tests(rows, features, target):
    """Compare each numeric feature across the levels of a categorical target."""
    tests, assumptions = [], []
    raw_p = []
    for f in features:
        groups_map = _group_values(rows, f, target)
        labels = sorted(groups_map.keys())
        groups = [groups_map[k] for k in labels]
        if len(groups) < 2 or any(len(g) < 3 for g in groups):
            tests.append({"feature": f, "target": target, "groups": labels,
                          "group_n": {k: len(v) for k, v in zip(labels, groups_map.items())},
                          "skipped": "insufficient group size (need >=3 per group)"})
            raw_p.append(None)
            continue
        k = len(groups)
        n = sum(len(g) for g in groups)
        shapiro = {lab: _shapiro(g) for lab, g in zip(labels, groups)}
        normal = all(v is not None and v["p"] > 0.05 for v in shapiro.values()) if HAS_SCIPY else None
        lev = _levene(groups) if k >= 2 else None
        equal_var = (lev["p"] > 0.05) if lev is not None else None
        rec = {"feature": f, "target": target, "groups": labels, "n": n,
               "group_n": {lab: len(g) for lab, g in zip(labels, groups)}}
        p = None
        if HAS_SCIPY:
            try:
                if k == 2:
                    if normal and equal_var:
                        stat, p = sps.ttest_ind(groups[0], groups[1], equal_var=True)
                        test = "student_t"
                    elif normal and equal_var is False:
                        stat, p = sps.ttest_ind(groups[0], groups[1], equal_var=False)
                        test = "welch_t"
                    else:
                        stat, p = sps.mannwhitneyu(groups[0], groups[1], alternative="two-sided")
                        test = "mann_whitney_u"
                    eff = _cohens_d(groups[0], groups[1])
                    eff_type = "cohens_d"
                else:
                    if normal and equal_var:
                        stat, p = sps.f_oneway(*groups)
                        test = "oneway_anova"
                        eff = _eta_sq_anova(groups)
                        eff_type = "eta_squared"
                    else:
                        stat, p = sps.kruskal(*groups)
                        test = "kruskal_wallis"
                        eff = _epsilon_sq_kruskal(stat, k, n)
                        eff_type = "epsilon_squared"
                rec.update({"test": test, "statistic": round(float(stat), 6),
                            "p": float(p), "effect": round(float(eff), 6) if eff is not None else None,
                            "effect_type": eff_type})
                p = float(p)
            except Exception as e:
                rec.update({"test": "failed", "error": str(e), "p": None})
        else:
            rec.update({"test": "unavailable_no_scipy", "p": None})
        rec["assumptions"] = {
            "normality_shapiro": shapiro,
            "normal": normal,
            "levene": lev,
            "equal_variance": equal_var,
            "alpha": 0.05,
        }
        rec["method_rationale"] = (
            "normal=%s, equal_variance=%s -> %s (alpha=0.05); effect=%s"
            % (normal, equal_var, rec.get("test"), rec.get("effect_type"))
        )
        tests.append(rec)
        raw_p.append(p)
        assumptions.append({"feature": f, "target": target, **rec["assumptions"]})

    adj = bh_correction(raw_p)
    for rec, q in zip(tests, adj):
        if rec.get("p") is not None and q is not None:
            rec["p_adj"] = float(q)
            rec["significant"] = bool(q < 0.05)
        elif rec.get("p") is None:
            rec["p_adj"] = None
            rec["significant"] = None
    return tests, assumptions


# ---------------------------------------------------------------------------
# correlations / regression
# ---------------------------------------------------------------------------
def correlation_analysis(rows, numeric_cols, max_cols=12):
    cols = numeric_cols[:max_cols]
    matrix, pairs = {}, []
    for a in cols:
        matrix[a] = {}
        for b in cols:
            if a == b:
                matrix[a][b] = 1.0
                continue
            xa = [r.get(a) for r in rows]
            xb = [r.get(b) for r in rows]
            r = pearson(xa, xb)
            matrix[a][b] = round(r, 4) if r is not None else None
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            r = matrix[a][b]
            if r is not None:
                pairs.append({"a": a, "b": b, "pearson_r": r, "abs_r": abs(r)})
    pairs.sort(key=lambda x: -x["abs_r"])
    return {"columns": cols, "matrix": matrix, "top_pairs": pairs[:10]}


def correlation_with_target(rows, target, features):
    out, raw_p = [], []
    tvals = [r.get(target) for r in rows]
    tnorm = _shapiro([v for v in tvals if v is not None]) if HAS_SCIPY else None
    for f in features:
        fv = [r.get(f) for r in rows]
        pairs = [(a, b) for a, b in zip(fv, tvals) if a is not None and b is not None]
        if len(pairs) < 3:
            continue
        xs = [p[0] for p in pairs]
        ys = [p[1] for p in pairs]
        rp = pearson(xs, ys)
        rs = spearman(xs, ys)
        pval = None
        method = "pearson" if (tnorm and tnorm["p"] > 0.05) else "spearman"
        try:
            if HAS_SCIPY:
                if method == "pearson":
                    _, pval = sps.pearsonr(xs, ys)
                else:
                    _, pval = sps.spearmanr(xs, ys)
        except Exception:
            pval = None
        out.append({"feature": f, "n": len(pairs), "pearson_r": round(rp, 4) if rp is not None else None,
                    "spearman_r": round(rs, 4) if rs is not None else None,
                    "method": method, "p": float(pval) if pval is not None else None})
        raw_p.append(float(pval) if pval is not None else None)
    adj = bh_correction(raw_p)
    for rec, q in zip(out, adj):
        if q is not None:
            rec["p_adj"] = float(q)
            rec["significant"] = bool(q < 0.05)
        else:
            rec["p_adj"] = None
            rec["significant"] = None
    return out


def regression(rows, target, features):
    """OLS regression of numeric target on numeric features (complete cases)."""
    use = [f for f in features if f != target]
    data = []
    for r in rows:
        y = r.get(target)
        xs = [r.get(f) for f in use]
        if y is None or any(v is None for v in xs):
            continue
        data.append((xs, y))
    n = len(data)
    if n < max(5, len(use) + 3):
        return {"skipped": "insufficient complete rows", "n": n, "features": use}
    X = [d[0] for d in data]
    y = [d[1] for d in data]
    fit = ols_fit(X, y)
    if not fit:
        return {"skipped": "singular design matrix", "n": n, "features": use}
    coeffs = []
    names = ["intercept"] + use
    for i, name in enumerate(names):
        b = fit["beta"][i]
        se = fit["se"][i]
        tval = (b / se) if (se not in (None, 0)) else None
        pval = None
        if tval is not None and HAS_SCIPY:
            try:
                pval = 2 * float(sps.t.sf(abs(tval), fit["n"] - fit["k"]))
            except Exception:
                pval = None
        coeffs.append({"term": name, "coef": round(b, 6),
                       "se": round(se, 6) if se is not None else None,
                       "t": round(tval, 4) if tval is not None else None,
                       "p": round(pval, 6) if pval is not None else None})
    return {"n": fit["n"], "k": fit["k"], "r2": round(fit["r2"], 6) if fit["r2"] is not None else None,
            "adj_r2": round(fit["adj_r2"], 6) if fit["adj_r2"] is not None else None,
            "resid_sd": round(fit["resid_sd"], 6) if fit["resid_sd"] is not None else None,
            "features": use, "coefficients": coeffs,
            "method": "OLS via normal equations (intercept included, complete cases)"}


# ---------------------------------------------------------------------------
# optional baseline classifier
# ---------------------------------------------------------------------------
def baseline_classifier(rows, target, features):
    if not HAS_SKLEARN:
        return {"available": False, "reason": "scikit-learn not installed"}
    use = [f for f in features if f != target]
    data = []
    for r in rows:
        y = r.get(target)
        xs = [r.get(f) for f in use]
        if y is None or any(v is None for v in xs):
            continue
        data.append((xs, str(y)))
    if len(data) < 30 or len(use) == 0:
        return {"available": False, "reason": "insufficient rows (%d) or features" % len(data)}
    labels = sorted({d[1] for d in data})
    if len(labels) < 2 or len(labels) > 20:
        return {"available": False, "reason": "target is not a small-class categorical"}
    try:
        from sklearn.model_selection import train_test_split
        from sklearn.linear_model import LogisticRegression
        from sklearn.neighbors import KNeighborsClassifier
        from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
        import numpy as np
        X = np.array([d[0] for d in data], dtype=float)
        y = np.array([d[1] for d in data])
        counts = {lab: int((y == lab).sum()) for lab in labels}
        strat = y if min(counts.values()) >= 2 else None
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=42, stratify=strat)
        if len(data) >= 80:
            clf = LogisticRegression(max_iter=2000)
            name = "logistic_regression"
        else:
            clf = KNeighborsClassifier(n_neighbors=3)
            name = "knn3"
        clf.fit(Xtr, ytr)
        pred = clf.predict(Xte)
        cm = confusion_matrix(yte, pred, labels=labels).tolist()
        return {"available": True, "model": name, "n_train": int(len(ytr)), "n_test": int(len(yte)),
                "labels": labels, "accuracy": round(float(accuracy_score(yte, pred)), 4),
                "macro_f1": round(float(f1_score(yte, pred, average="macro")), 4),
                "confusion_matrix": cm, "random_state": 42,
                "note": "deterministic baseline on a 70/30 split; not a tuned model"}
    except Exception as e:
        return {"available": False, "reason": "classifier failed: %s" % e}


# ---------------------------------------------------------------------------
# main analysis entry
# ---------------------------------------------------------------------------
def analyze(columns, rows, dtypes, data_dictionary, task_text, outlier_stats=None):
    notes, anomalies, findings, rationale = [], [], [], []
    numeric_cols = [c for c in columns if dtypes.get(c) == "numeric"]
    # exclude constant / empty columns
    usable_num = []
    for c in numeric_cols:
        vals = [r.get(c) for r in rows if r.get(c) is not None]
        if len(vals) >= 3 and len(set(vals)) > 1:
            usable_num.append(c)
        else:
            notes.append("numeric column `%s` excluded from tests (constant or too few values)" % c)
    cat_cols = [c for c in columns
                if dtypes.get(c) in ("categorical", "text")
                and 2 <= len({str(r.get(c)) for r in rows if r.get(c) is not None}) <= 20]

    target, target_kind, target_reason = detect_target(columns, dtypes, data_dictionary, task_text)
    if target and target_kind == "numeric" and target not in usable_num:
        target_kind = "numeric"
    if target:
        rationale.append("target column `%s` (%s): %s" % (target, target_kind, target_reason))
    else:
        rationale.append("no target column detected (%s); running exploratory analysis" % target_reason)

    desc = describe(columns, rows, dtypes)
    result = {
        "target": None if not target else {"column": target, "kind": target_kind,
                                            "reason": target_reason},
        "descriptive": desc,
        "tests": [],
        "assumptions": [],
        "correlations": None,
        "target_correlations": None,
        "regression": None,
        "classification": None,
        "method_rationale": rationale,
        "notes": notes,
    }

    features = [c for c in usable_num if c != target][:20]

    # ---- group comparison ---------------------------------------------------
    if target and target_kind == "categorical" and features:
        tests, assum = group_tests(rows, features, target)
        result["tests"] = tests
        result["assumptions"] = assum
        for t in tests:
            if t.get("significant") is True:
                findings.append({
                    "statement": "`%s` differs across `%s` groups (%s: statistic=%s, p_adj=%s, %s=%s)"
                                 % (t["feature"], target, t.get("test"), fmt_num(t.get("statistic")),
                                    fmt_num(t.get("p_adj")), t.get("effect_type"), fmt_num(t.get("effect"))),
                    "evidence": "stats.tests[%s]" % t["feature"],
                    "value": t.get("p_adj"),
                })
        result["classification"] = baseline_classifier(rows, target, features)

    # ---- no categorical target but categorical columns exist -> exploratory group tests
    if (not target or target_kind == "numeric") and cat_cols and usable_num:
        gcol = None
        for c in cat_cols:
            if norm_key(c) in GROUP_HINTS or any(h in norm_key(c) for h in GROUP_HINTS):
                gcol = c
                break
        if gcol is None:
            gcol = cat_cols[0]
        feats = [c for c in usable_num if c != gcol][:20]
        if feats:
            tests, assum = group_tests(rows, feats, gcol)
            if target_kind == "numeric":
                result["exploratory_tests"] = tests
            else:
                result["tests"] = tests
                result["assumptions"] = assum
            rationale.append("exploratory group comparison by `%s` (categorical column, %d levels)"
                             % (gcol, len({str(r.get(gcol)) for r in rows if r.get(gcol) is not None})))

    # ---- numeric target -> correlations + regression ---------------------------
    if target and target_kind == "numeric" and features:
        result["target_correlations"] = correlation_with_target(rows, target, features)
        result["regression"] = regression(rows, target, features)
        for c in result["target_correlations"] or []:
            if c.get("significant") and c.get("method") == "spearman":
                pass
        tc = result["target_correlations"] or []
        tc_sorted = sorted([c for c in tc if c.get("spearman_r") is not None],
                           key=lambda x: -abs(x["spearman_r"]))
        for c in tc_sorted[:5]:
            findings.append({
                "statement": "`%s` correlates with `%s` (%s r=%s, p_adj=%s)"
                             % (c["feature"], target, c["method"],
                                fmt_num(c.get("spearman_r") if c["method"] == "spearman" else c.get("pearson_r")),
                                fmt_num(c.get("p_adj"))),
                "evidence": "stats.target_correlations[%s]" % c["feature"],
                "value": c.get("spearman_r"),
            })
        reg = result["regression"]
        if reg and reg.get("r2") is not None:
            findings.append({
                "statement": "OLS regression on `%s`: R2=%s, adj_R2=%s, n=%d"
                             % (target, fmt_num(reg["r2"]), fmt_num(reg.get("adj_r2")), reg["n"]),
                "evidence": "stats.regression",
                "value": reg["r2"],
            })

    # ---- correlation matrix ------------------------------------------------------
    if len(usable_num) >= 2:
        result["correlations"] = correlation_analysis(rows, usable_num)
        if not (target and target_kind == "numeric"):
            for p in (result["correlations"]["top_pairs"] or [])[:3]:
                findings.append({
                    "statement": "strongest correlation: `%s` vs `%s` (r=%s)"
                                 % (p["a"], p["b"], fmt_num(p["pearson_r"])),
                    "evidence": "stats.correlations.matrix",
                    "value": p["pearson_r"],
                })

    # ---- method rationale ------------------------------------------------------------
    if result["tests"]:
        rationale.append("group comparison uses Shapiro-Wilk (alpha=0.05) + Levene (median-centred) "
                         "to choose Student/Welch t or Mann-Whitney (2 groups) / ANOVA or Kruskal-Wallis "
                         "(>2 groups); BH correction across features")
    if result["regression"] and result["regression"].get("r2") is not None:
        rationale.append("regression is OLS via normal equations on complete cases; coefficients "
                         "reported with standard errors and t-based p-values")
    if result["classification"] and result["classification"].get("available"):
        rationale.append("baseline classifier is a deterministic 70/30 split (random_state=42), "
                         "reported only as a reference")

    result["findings"] = findings[:10]
    result["notes"] = notes
    return result
