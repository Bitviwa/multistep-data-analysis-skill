"""report.py — render report.md from the result payload (numbers come from result.json only).

The report is written as a lab-meeting-ready document: summary, data & task,
cleaning ledger, statistics, figures, SQL, checks, anomalies/uncertainties,
reproduction. Every number is read from the result dict (single source of truth).
"""
from __future__ import annotations

from pipeline_lib import fmt_num, truncate


def _tbl(headers, rows):
    out = ["| " + " | ".join(str(h) for h in headers) + " |",
           "| " + " | ".join(["---"] * len(headers)) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in r) + " |")
    return "\n".join(out)


def render_report(result):
    L = []
    A = L.append
    case_id = result.get("case_id", "unknown")
    status = result.get("status", "unknown")
    tables_meta = result.get("tables") or {}
    main_meta = tables_meta.get("main_table") or {}
    A("# 科研数据分析报告 — %s" % case_id)
    A("")
    A("> 状态：**%s** ｜ 生成：%s v%s（确定性流水线） ｜ 数据：%s（%s 行 × %s 列）"
      % (status, (result.get("skill") or {}).get("name", "weekly-skill"),
         (result.get("skill") or {}).get("version", ""),
         main_meta.get("name", "n/a"), main_meta.get("n_rows", "n/a"), main_meta.get("n_cols", "n/a")))
    A("")
    A("## 摘要")
    A("")
    A(result.get("summary") or "（无摘要）")
    A("")
    findings = result.get("findings") or []
    if findings:
        A("### 主要发现")
        for i, f in enumerate(findings[:8], 1):
            A("%d. %s" % (i, f.get("statement", "")))
        A("")

    # 1 data & task
    A("## 1. 数据与任务")
    A("")
    task_excerpt = result.get("task_excerpt") or ""
    if task_excerpt:
        A("- 任务要点：%s" % truncate(task_excerpt, 300))
    A("- 输入文件：")
    for s in (result.get("sources") or [])[:10]:
        A("  - `%s`（%s 字节，sha256 `%s`）" % (s.get("name", s.get("path", "?")), s.get("size", "?"),
                                               str(s.get("sha256", ""))[:12]))
    dd = result.get("data_dictionary") or {}
    if dd:
        A("")
        A("### 字段字典（前 15 列）")
        rows = []
        for c, d in list(dd.items())[:15]:
            rows.append([c, d.get("dtype", "?"), d.get("role", "?"), d.get("missing", "?"),
                         truncate(d.get("description", ""), 60) or "-"])
        A(_tbl(["字段", "类型", "角色", "缺失", "说明"], rows))
    A("")

    # 2 cleaning
    A("## 2. 数据质量与清洗")
    A("")
    cleaning = result.get("cleaning") or {}
    rules = cleaning.get("rules_applied") or []
    if rules:
        A("### 规则表")
        A(_tbl(["规则", "名称", "生效", "影响", "说明"],
               [[r.get("id"), r.get("name"), "是" if r.get("applied") else "否", r.get("affected", 0),
                 truncate(r.get("detail", ""), 90)] for r in rules]))
        A("")
    ledger = cleaning.get("row_ledger") or []
    if ledger:
        A("### 行数账本")
        A(_tbl(["步骤", "动作", "前", "后", "删除", "影响单元格"],
               [[l.get("step"), l.get("action"), l.get("rows_before"), l.get("rows_after"),
                 l.get("rows_removed"), l.get("cells_affected")] for l in ledger]))
        A("")
    q = cleaning.get("quality") or {}
    if q:
        A("质量摘要：清洗后 %s 行 × %s 列；去重删除 %s 行；缺失 %s 格（%s%%）；类型不符 %s；IQR 标记异常 %s 格；常量列 %s；全空列 %s。"
          % (q.get("n_rows"), q.get("n_cols"), q.get("rows_removed_as_duplicates", 0),
             q.get("missing_cells", 0), round(100 * float(q.get("missing_ratio") or 0), 2),
             q.get("type_mismatches", 0), q.get("outlier_cells_flagged", 0),
             q.get("constant_columns") or "无", q.get("empty_columns") or "无"))
        A("")

    # 3 statistics
    A("## 3. 统计结果")
    A("")
    stats = result.get("stats") or {}
    tgt = stats.get("target")
    if tgt:
        A("目标列：`%s`（%s）；选择依据：%s" % (tgt.get("column"), tgt.get("kind"), tgt.get("reason", "")))
    else:
        A("未检测到明确目标列，按探索性分析处理。")
    A("")
    desc = (stats.get("descriptive") or {}).get("numeric") or {}
    if desc:
        A("### 描述统计（数值列）")
        rows = []
        for c, d in list(desc.items())[:15]:
            rows.append([c, d.get("n"), fmt_num(d.get("mean")), fmt_num(d.get("std")),
                         fmt_num(d.get("min")), fmt_num(d.get("median")), fmt_num(d.get("max")),
                         fmt_num(d.get("skew"))])
        A(_tbl(["字段", "n", "均值", "标准差", "最小", "中位", "最大", "偏度"], rows))
        A("")
    tests = stats.get("tests") or []
    if tests:
        A("### 组间比较（含前提检查与 BH 校正）")
        rows = []
        for t in tests[:15]:
            rows.append([t.get("feature"), t.get("test") or t.get("skipped"),
                         fmt_num(t.get("statistic")), fmt_num(t.get("p")), fmt_num(t.get("p_adj")),
                         "%s=%s" % (t.get("effect_type", ""), fmt_num(t.get("effect"))),
                         "是" if t.get("significant") else ("否" if t.get("significant") is False else "-")])
        A(_tbl(["特征", "检验", "统计量", "p", "p_adj", "效应量", "显著"], rows))
        A("")
    reg = stats.get("regression")
    if reg and reg.get("r2") is not None:
        A("### 线性回归（OLS）")
        A("n=%s，R²=%s，调整 R²=%s，残差标准差=%s。"
          % (reg.get("n"), fmt_num(reg.get("r2")), fmt_num(reg.get("adj_r2")), fmt_num(reg.get("resid_sd"))))
        rows = [[c.get("term"), fmt_num(c.get("coef")), fmt_num(c.get("se")), fmt_num(c.get("t")),
                 fmt_num(c.get("p"))] for c in reg.get("coefficients", [])[:15]]
        A(_tbl(["项", "系数", "标准误", "t", "p"], rows))
        A("")
    clf = stats.get("classification")
    if clf and clf.get("available"):
        A("### 基线分类（参考）")
        A("模型 %s，训练 %s / 测试 %s，准确率 %s，宏平均 F1 %s（random_state=42）。"
          % (clf.get("model"), clf.get("n_train"), clf.get("n_test"),
             fmt_num(clf.get("accuracy")), fmt_num(clf.get("macro_f1"))))
        A("")
    rationale = stats.get("method_rationale") or []
    if rationale:
        A("### 方法选择说明")
        for r in rationale:
            A("- %s" % r)
        A("")

    # 4 figures
    figs = result.get("figures") or []
    A("## 4. 图表")
    A("")
    if figs:
        for f in figs:
            A("- **%s**（%s）：`%s` ｜ 数据表 `%s`" % (f.get("title"), f.get("type"), f.get("png"), f.get("data")))
            A("  - 图注：%s" % f.get("caption"))
    else:
        A("（无图表产物）")
    A("")

    # 5 sql
    sql = result.get("sql") or {}
    if sql.get("databases"):
        A("## 5. 数据库（SQLite）")
        A("")
        for db in sql["databases"]:
            A("- `%s`：%s 张表，状态 %s%s"
              % (db.get("path"), len(db.get("tables") or []), "ok" if db.get("ok") else "error",
                 "，错误：" + str(db.get("error")) if db.get("error") else ""))
            for t in (db.get("tables") or [])[:10]:
                A("  - 表 `%s`：%s 行，%s 列（%s）" % (t.get("name"), t.get("rows"), len(t.get("columns") or []),
                                                   ", ".join(t.get("column_names") or [])[:120]))
        qs = sql.get("queries") or []
        errs = [q for q in qs if q.get("error")]
        A("- 共执行查询 %d 条，失败 %d 条。" % (len(qs), len(errs)))
        if errs:
            for q in errs[:5]:
                A("  - 失败查询（%s）：%s → %s" % (q.get("purpose"), truncate(q.get("sql"), 80), q.get("error")))
        A("")

    # 6 checks
    checks = result.get("checks") or []
    A("## 6. 质量检查")
    A("")
    if checks:
        A(_tbl(["检查点", "状态", "说明"],
               [[c.get("checkpoint"), c.get("status"), truncate(c.get("detail", ""), 110)] for c in checks]))
    else:
        A("（无检查记录）")
    A("")

    # 7 anomalies
    A("## 7. 异常、不确定性与限制")
    A("")
    an = result.get("anomalies") or []
    if an:
        A("### 异常与处置")
        for a in an[:15]:
            A("- [%s] %s → %s" % (a.get("type"), truncate(a.get("detail", ""), 120),
                                  truncate(a.get("handling", ""), 100) or "已记录"))
    else:
        A("### 异常与处置\n- 未发现需要报告的异常。")
    A("")
    unc = result.get("uncertainties") or []
    if unc:
        A("### 不确定性")
        for u in unc[:15]:
            A("- %s：%s" % (u.get("topic"), truncate(u.get("detail", ""), 160)))
    A("")
    lim = result.get("limits") or []
    if lim:
        A("### 限制")
        for x in lim[:10]:
            A("- %s" % x)
    A("")

    # 8 reproduction
    A("## 8. 复现")
    A("")
    rec = result.get("recompute") or {}
    A("- 复算校验：%s（检查 %s 项，通过 %s 项）" % ("通过" if rec.get("passed") else "未通过/部分",
                                                rec.get("checked", 0), rec.get("passed_count", 0)))
    mf = result.get("manifest") or {}
    rt = mf.get("runtime") or {}
    A("- 运行环境：Python %s；numpy=%s；pandas=%s；scipy=%s；matplotlib=%s；sklearn=%s"
      % (rt.get("python"), (rt.get("packages") or {}).get("numpy"), (rt.get("packages") or {}).get("pandas"),
         (rt.get("packages") or {}).get("scipy"), (rt.get("packages") or {}).get("matplotlib"),
         (rt.get("packages") or {}).get("sklearn")))
    A("- 重跑命令：`python3 /skills/weekly-skill/scripts/run_pipeline.py --case /input/case.json "
      "--task /input/task.md --out /app/output --work /app/work`")
    A("- 产物清单：见 `manifest.json`（每个文件的大小与 sha256）。")
    A("")
    return "\n".join(L) + "\n"
