# 示意输出（示例，非正式案例结果）

> **EXAMPLE ONLY / 示例**：以下内容由 `weekly-skill` 在 `examples/example_data.csv`（12 行合成小数据）上实际运行得到，仅用于演示接口与输出结构，**不是官方评测案例的结果，也不是预制答案**。

## stdout（≤10 行）

```text
[weekly-skill] status=success case=example-demo
data=example_data.csv rows=12 cols=3 -> clean 12 rows (dup_removed=0 missing=0 outliers=0)
stats: tests=2 significant=2 regression_r2=NA classifier=n/a
figures=4 sql_queries=0 checks=10 warn/fail=0 recompute=pass
output: /app/output/result.json | report.md | manifest.json
next: read result.json (summary/status) and report.md; done.
```

## `result.json`（字段截取，示例）

```json
{
  "case_id": "example-demo",
  "status": "success",
  "summary": "输入 example_data.csv（12 行 × 3 列），清洗后 12 行（去重删除 0 行，缺失 0 格，IQR 标记异常 0 格）；主要发现：`x1` differs across `group` groups (student_t: statistic=-9.2582, p_adj=3.2066e-06, cohens_d=-5.3452)",
  "output_contract_echo": {"summary": "string", "findings": "list", "figures": "list", "checks": "list", "report": "path"},
  "contract_check": {"satisfied": true, "complete": true, "required": ["summary", "findings", "figures", "checks", "report"], "present": ["summary", "findings", "figures", "checks", "report"], "missing": [], "null_fields": []},
  "findings": [
    {"statement": "`x1` differs across `group` groups (student_t: statistic=-9.2582, p_adj=3.2066e-06, cohens_d=-5.3452)", "evidence": "stats.tests[x1]", "value": 3.2066e-06},
    {"statement": "`x2` differs across `group` groups (student_t: statistic=-10.3475, p_adj=2.3225e-06, cohens_d=-5.9741)", "evidence": "stats.tests[x2]", "value": 2.3225e-06},
    {"statement": "strongest correlation: `x1` vs `x2` (r=0.9469)", "evidence": "stats.correlations.matrix", "value": 0.9469}
  ],
  "checks": [
    {"checkpoint": "missing_values", "status": "pass"},
    {"checkpoint": "outliers", "status": "pass"},
    {"checkpoint": "duplicate_records", "status": "pass"},
    {"checkpoint": "statistical_assumptions", "status": "pass"},
    {"checkpoint": "chart_selection", "status": "pass"},
    {"checkpoint": "code_run", "status": "pass"},
    {"checkpoint": "database_fields", "status": "not_applicable"},
    {"checkpoint": "code_run_and_recompute", "status": "pass"},
    {"checkpoint": "output_contract", "status": "pass"},
    {"checkpoint": "artifact_volume", "status": "pass"}
  ],
  "recompute": {"checked": 5, "passed_count": 5, "passed": true},
  "skill": {"name": "weekly-skill", "version": "1.0.0", "used": true}
}
```

## 产物清单（示例）

```text
/app/output/
├── result.json
├── report.md
├── manifest.json
├── clean_table.csv
├── raw_snapshot.json
├── rules_applied.json
├── row_ledger.json
├── data_dictionary.json
├── stats_results.json
├── sql_results.json
├── task_profile.json
└── figures/
    ├── index.json
    ├── fig1_distributions.png / .csv
    ├── fig2_group_box.png / .csv
    ├── fig3_correlation.png / .csv
    └── fig4_scatter.png / .csv
```
