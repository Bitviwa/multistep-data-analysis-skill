"""viz.py — deterministic, chart-type-aware figures with data tables and captions.

Every figure is written as PNG + a CSV with the exact aggregated data behind it
+ an entry in figures/index.json (chart type, axes, aggregation level, n, error
representation). Chart titles/labels are English so they render without CJK
fonts in minimal containers. If matplotlib is missing, data tables are still
produced and the index marks the figure as degraded.
"""
from __future__ import annotations

import csv
import math
import os

from pipeline_lib import (
    HAS_MPL, mpl, quantile, mean, stdev, median, fmt_num, pearson,
)


def _write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def _setup_mpl():
    mpl.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.dpi": 80, "savefig.dpi": 80, "font.size": 8,
        "axes.titlesize": 9, "axes.labelsize": 8, "figure.autolayout": True,
    })
    return plt


def _sample_even(seq, k=300):
    n = len(seq)
    if n <= k:
        return list(seq)
    step = n / float(k)
    return [seq[int(i * step)] for i in range(k)]


def make_figures(out_dir, columns, rows, dtypes, stats_result, target=None):
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)
    index = []
    degraded = None
    plt = None
    if HAS_MPL:
        try:
            plt = _setup_mpl()
        except Exception as e:  # pragma: no cover
            degraded = "matplotlib setup failed: %s" % e
    else:
        degraded = "matplotlib not installed; only figure data tables are produced"

    num_cols = [c for c in columns if dtypes.get(c) == "numeric"]
    num_cols = [c for c in num_cols if any(r.get(c) is not None for r in rows)]
    cat_target = target if (target and target.get("kind") == "categorical") else None
    tcol = cat_target["column"] if cat_target else None

    # ---------------- fig1: distributions -----------------------------------
    feats1 = num_cols[:6]
    if feats1:
        csv_path = os.path.join(fig_dir, "fig1_distributions.csv")
        data_rows, n_used = [], 0
        for c in feats1:
            xs = [r.get(c) for r in rows if r.get(c) is not None]
            n_used = max(n_used, len(xs))
            if len(xs) < 2:
                continue
            lo, hi = min(xs), max(xs)
            nb = max(5, min(20, int(math.sqrt(len(xs)))))
            if hi == lo:
                nb = 1
            width = (hi - lo) / nb if nb > 1 else 1.0
            counts = [0] * nb
            for v in xs:
                b = 0 if nb == 1 else min(nb - 1, int((v - lo) / width))
                counts[b] += 1
            for b in range(nb):
                data_rows.append([c, round(lo + b * width, 6),
                                  round(lo + (b + 1) * width, 6), counts[b]])
        _write_csv(csv_path, ["feature", "bin_left", "bin_right", "count"], data_rows)
        png_path = os.path.join(fig_dir, "fig1_distributions.png")
        ok = False
        if plt is not None:
            try:
                k = len(feats1)
                ncols = 3 if k > 4 else 2
                nrows = int(math.ceil(k / float(ncols)))
                fig, axes = plt.subplots(nrows, ncols, figsize=(3.0 * ncols, 2.3 * nrows))
                axes = axes.flatten() if hasattr(axes, "flatten") else [axes]
                for i, c in enumerate(feats1):
                    xs = [r.get(c) for r in rows if r.get(c) is not None]
                    ax = axes[i]
                    if len(xs) >= 2:
                        ax.hist(xs, bins=max(5, min(20, int(math.sqrt(len(xs))))))
                    ax.set_title(str(c)[:28])
                    ax.set_xlabel("value")
                    ax.set_ylabel("count")
                for j in range(k, len(axes)):
                    axes[j].axis("off")
                fig.suptitle("Fig 1. Distributions of numeric features (n=%d rows)" % len(rows), fontsize=10)
                fig.savefig(png_path, bbox_inches="tight")
                plt.close(fig)
                ok = True
            except Exception as e:
                degraded = degraded or ("fig1 failed: %s" % e)
        index.append({
            "id": "fig1", "title": "Distributions of numeric features", "type": "histogram_grid",
            "png": "figures/fig1_distributions.png" if ok else None,
            "data": "figures/fig1_distributions.csv",
            "caption": "Histograms of %s; x=value, y=count, bins=auto (sqrt rule, 5-20); no error bars; n=%d rows"
                       % (", ".join(feats1), len(rows)),
            "n": len(rows),
            "encoding": {"x": "value", "y": "count", "agg": "bin counts", "error": "none"},
            "degraded": None if ok else degraded,
        })

    # ---------------- fig2: grouped boxplots ----------------------------------
    if tcol and num_cols:
        feats2 = [c for c in num_cols if c != tcol][:6]
        groups = {}
        for r in rows:
            g = r.get(tcol)
            if g is not None:
                groups.setdefault(str(g), [])
        labels = sorted(groups.keys())
        if feats2 and labels:
            csv_path = os.path.join(fig_dir, "fig2_group_box.csv")
            data_rows = []
            for c in feats2:
                for lab in labels:
                    xs = [r.get(c) for r in rows if r.get(c) is not None and str(r.get(tcol)) == lab]
                    if not xs:
                        continue
                    data_rows.append([c, lab, len(xs), round(median(xs), 6),
                                      round(quantile(xs, 0.25), 6), round(quantile(xs, 0.75), 6),
                                      round(min(xs), 6), round(max(xs), 6)])
            _write_csv(csv_path, ["feature", "group", "n", "median", "q1", "q3", "min", "max"], data_rows)
            png_path = os.path.join(fig_dir, "fig2_group_box.png")
            ok = False
            if plt is not None:
                try:
                    k = len(feats2)
                    ncols = 3 if k > 4 else 2
                    nrows = int(math.ceil(k / float(ncols)))
                    fig, axes = plt.subplots(nrows, ncols, figsize=(3.0 * ncols, 2.4 * nrows))
                    axes = axes.flatten() if hasattr(axes, "flatten") else [axes]
                    for i, c in enumerate(feats2):
                        data = []
                        for lab in labels:
                            xs = [r.get(c) for r in rows if r.get(c) is not None and str(r.get(tcol)) == lab]
                            data.append(xs)
                        ax = axes[i]
                        ax.boxplot([d if d else [0] for d in data])
                        ax.set_xticklabels([str(l)[:10] for l in labels], rotation=20)
                        ax.set_title("%s by %s" % (str(c)[:22], str(tcol)[:16]))
                        ax.set_ylabel("value")
                    for j in range(k, len(axes)):
                        axes[j].axis("off")
                    fig.suptitle("Fig 2. Group comparison: boxplots by %s" % tcol, fontsize=10)
                    fig.savefig(png_path, bbox_inches="tight")
                    plt.close(fig)
                    ok = True
                except Exception as e:
                    degraded = degraded or ("fig2 failed: %s" % e)
            index.append({
                "id": "fig2", "title": "Group comparison boxplots by %s" % tcol,
                "type": "grouped_boxplot",
                "png": "figures/fig2_group_box.png" if ok else None,
                "data": "figures/fig2_group_box.csv",
                "caption": "Boxplots of %s grouped by %s; box=IQR (Q1-Q3), line=median, whiskers=1.5*IQR; "
                           "no outlier trimming; group sizes: %s"
                           % (", ".join(feats2), tcol,
                              ", ".join("%s=%d" % (l, sum(1 for r in rows if str(r.get(tcol)) == l)) for l in labels)),
                "n": len(rows),
                "encoding": {"x": tcol, "y": "value", "agg": "per-group distribution", "error": "IQR whiskers"},
                "degraded": None if ok else degraded,
            })

    # ---------------- fig3: correlation heatmap --------------------------------
    corr = (stats_result or {}).get("correlations")
    if corr and len(corr.get("columns", [])) >= 2:
        cols3 = corr["columns"]
        csv_path = os.path.join(fig_dir, "fig3_correlation.csv")
        data_rows = []
        for a in cols3:
            for b in cols3:
                data_rows.append([a, b, corr["matrix"][a][b]])
        _write_csv(csv_path, ["row", "col", "pearson_r"], data_rows)
        png_path = os.path.join(fig_dir, "fig3_correlation.png")
        ok = False
        if plt is not None:
            try:
                n = len(cols3)
                fig, ax = plt.subplots(figsize=(max(3.2, 0.45 * n + 1.5), max(2.8, 0.45 * n + 1.2)))
                mat = [[(corr["matrix"][a][b] if corr["matrix"][a][b] is not None else 0.0) for b in cols3]
                       for a in cols3]
                im = ax.imshow(mat, vmin=-1, vmax=1, cmap="RdBu_r")
                ax.set_xticks(range(n))
                ax.set_yticks(range(n))
                ax.set_xticklabels([str(c)[:14] for c in cols3], rotation=45, ha="right")
                ax.set_yticklabels([str(c)[:14] for c in cols3])
                fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
                ax.set_title("Fig 3. Pearson correlation matrix")
                fig.savefig(png_path, bbox_inches="tight")
                plt.close(fig)
                ok = True
            except Exception as e:
                degraded = degraded or ("fig3 failed: %s" % e)
        index.append({
            "id": "fig3", "title": "Pearson correlation matrix", "type": "heatmap",
            "png": "figures/fig3_correlation.png" if ok else None,
            "data": "figures/fig3_correlation.csv",
            "caption": "Pairwise Pearson r among %s (pairwise-complete observations); colour scale [-1,1]"
                       % ", ".join(cols3),
            "n": len(rows),
            "encoding": {"x": "feature", "y": "feature", "agg": "pairwise r", "error": "none"},
            "degraded": None if ok else degraded,
        })

    # ---------------- fig4: scatter + linear fit --------------------------------
    if len(num_cols) >= 2:
        pairs = (corr or {}).get("top_pairs") or []
        if pairs:
            a, b = pairs[0]["a"], pairs[0]["b"]
        else:
            a, b = num_cols[0], num_cols[1]
        pts = [(r.get(a), r.get(b)) for r in rows if r.get(a) is not None and r.get(b) is not None]
        if len(pts) >= 3:
            pts_s = _sample_even(pts, 300)
            csv_path = os.path.join(fig_dir, "fig4_scatter.csv")
            _write_csv(csv_path, [a, b], [[round(x, 6), round(y, 6)] for x, y in pts_s])
            png_path = os.path.join(fig_dir, "fig4_scatter.png")
            ok = False
            if plt is not None:
                try:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    fig, ax = plt.subplots(figsize=(4.2, 3.0))
                    ax.scatter([p[0] for p in pts_s], [p[1] for p in pts_s], s=8, alpha=0.6)
                    # least squares line
                    mx, my = mean(xs), mean(ys)
                    sxx = sum((x - mx) ** 2 for x in xs)
                    if sxx > 0:
                        slope = sum((x - mx) * (y - my) for x, y in pts) / sxx
                        intercept = my - slope * mx
                        x0, x1 = min(xs), max(xs)
                        ax.plot([x0, x1], [intercept + slope * x0, intercept + slope * x1], color="crimson")
                    ax.set_xlabel(str(a)[:24])
                    ax.set_ylabel(str(b)[:24])
                    ax.set_title("Fig 4. %s vs %s (n=%d)" % (str(a)[:18], str(b)[:18], len(pts)))
                    fig.savefig(png_path, bbox_inches="tight")
                    plt.close(fig)
                    ok = True
                except Exception as e:
                    degraded = degraded or ("fig4 failed: %s" % e)
            index.append({
                "id": "fig4", "title": "%s vs %s scatter with linear fit" % (a, b), "type": "scatter_fit",
                "png": "figures/fig4_scatter.png" if ok else None,
                "data": "figures/fig4_scatter.csv",
                "caption": "Scatter of %s (x) vs %s (y) with OLS line; points shown: %d of %d (even subsample); "
                           "r=%s" % (a, b, len(pts_s), len(pts), fmt_num(pearson(xs, ys))),
                "n": len(pts),
                "encoding": {"x": a, "y": b, "agg": "raw pairs (subsampled for display)", "error": "none"},
                "degraded": None if ok else degraded,
            })

    # ---------------- fig5: confusion matrix --------------------------------------
    clf = (stats_result or {}).get("classification") or {}
    if clf.get("available") and clf.get("confusion_matrix"):
        cm = clf["confusion_matrix"]
        labels = clf.get("labels", [])
        csv_path = os.path.join(fig_dir, "fig5_confusion.csv")
        data_rows = [[labels[i] if i < len(labels) else str(i), labels[j] if j < len(labels) else str(j), cm[i][j]]
                     for i in range(len(cm)) for j in range(len(cm[i]))]
        _write_csv(csv_path, ["true_label", "predicted_label", "count"], data_rows)
        png_path = os.path.join(fig_dir, "fig5_confusion.png")
        ok = False
        if plt is not None:
            try:
                fig, ax = plt.subplots(figsize=(0.6 * len(labels) + 1.6, 0.6 * len(labels) + 1.2))
                ax.imshow(cm, cmap="Blues")
                ax.set_xticks(range(len(labels)))
                ax.set_yticks(range(len(labels)))
                ax.set_xticklabels([str(l)[:10] for l in labels], rotation=30)
                ax.set_yticklabels([str(l)[:10] for l in labels])
                for i in range(len(cm)):
                    for j in range(len(cm[i])):
                        ax.text(j, i, str(cm[i][j]), ha="center", va="center", fontsize=8)
                ax.set_xlabel("predicted")
                ax.set_ylabel("true")
                ax.set_title("Fig 5. Confusion matrix (%s, acc=%s)" % (clf.get("model"), fmt_num(clf.get("accuracy"))))
                fig.savefig(png_path, bbox_inches="tight")
                plt.close(fig)
                ok = True
            except Exception as e:
                degraded = degraded or ("fig5 failed: %s" % e)
        index.append({
            "id": "fig5", "title": "Confusion matrix of baseline classifier", "type": "confusion_matrix",
            "png": "figures/fig5_confusion.png" if ok else None,
            "data": "figures/fig5_confusion.csv",
            "caption": "Confusion matrix of %s baseline on 30%% hold-out (n_test=%s, accuracy=%s, macro_f1=%s)"
                       % (clf.get("model"), clf.get("n_test"), fmt_num(clf.get("accuracy")),
                          fmt_num(clf.get("macro_f1"))),
            "n": clf.get("n_test"),
            "encoding": {"x": "predicted label", "y": "true label", "agg": "counts", "error": "none"},
            "degraded": None if ok else degraded,
        })

    return {"figures": index, "degraded": degraded}
