# DESIGN — 机制、创新点与边界（问题 → 机制 → 证据 → 边界）

> 对应评分维度「创新增益 15（新增能力 5 / 方法改进 5 / 创新证据 5）」。每个机制都写清：解决什么基础 Agent 的失败模式、怎么实现、证据在哪、边界是什么。

## M1 契约驱动输出对齐（contract_first_output_alignment）

- **问题**：运行时才出现的 `output_contract` 字段名不可预知；基础 Agent 常漏字段、或把契约字段写成自说自话的结构。
- **机制**：`contract.parse_contract` 递归解析 dict / list / 自然语言字符串三种形态；`contract.fill_contract_fields` 先精确匹配、再模糊关键词映射（`FUZZY`），命中即填、未命中写 `null` 并在 `contract_gaps` 记原因；`output_contract_echo` 原样回显；`contract_check` 给出 satisfied/complete/missing/null_fields。
- **证据**：`result.json:output_contract_echo / contract_check / contract_gaps`；`checks` 的 `output_contract` 项；本地自测覆盖 dict（t1）、list（t2）、str（t3）三种契约形态与模糊字段（t11）。
- **边界**：字段语义无法从名字推断且无对应计算结果时，只能写 null + 原因；不编造字段值。

## M2 行数账本与规则即执行日志（row_ledger_cleaning_audit）

- **问题**：清洗"说一套做一套"、静默丢行、异常值被悄悄删掉。
- **机制**：`clean.clean_table` 的 C1–C6 规则逐条记录 `applied / affected / detail`；`row_ledger` 记录每步 rows_before / rows_after / rows_removed / cells_affected；重复行按显式规则（keep first）删除并给样本行号；异常值只用 IQR 标记（不删除）；缺失值仅在"数值列 + ≤5% + n≥20"时中位数填补，其余保留并报告。
- **证据**：`result.json:cleaning.rules_applied / row_ledger / quality / outlier_stats / missing_stats`；`anomalies`（duplicates_removed / type_mismatch / outliers_flagged / missing_values_imputed…）。
- **边界**：不做复杂插补、不做自动剔除；IQR 阈值固定 1.5 倍（可改 `clean.py` 参数）。

## M3 前提门控的检验选择（assumption_gated_test_selection）

- **问题**：基础 Agent 常直接跑 t 检验，不检查正态性/方差齐性，不做多重比较校正，不报效应量。
- **机制**：每组 Shapiro-Wilk（3≤n≤5000）+ Levene（median-centred）→ 2 组选 Student t / Welch t / Mann-Whitney U，多组选 one-way ANOVA / Kruskal-Wallis；效应量 Cohen's d / eta² / epsilon²；BH 校正；每条检验写 `assumptions` 与 `method_rationale`。
- **证据**：`result.json:stats.tests[].assumptions / p / p_adj / effect / effect_type / method_rationale`；`stats.assumptions`；`checks` 的 `statistical_assumptions` 项。
- **边界**：alpha=0.05 固定；Shapiro 对 n>5000 跳过；无 scipy 时跳过检验并记 uncertainty。

## M4 数字同源（number_provenance_single_source）

- **问题**：报告里的数字与结果表/图不一致（手写数字、口径漂移）。
- **机制**：`report.render_report` 只读 `result.json` 字典渲染，不引入任何独立数字；图的数据来自同一张 `clean_table`。
- **证据**：`report.md` 与 `result.json` 字段一一对应；`report.md` 的「0. 一页速览」直接由 result 字段渲染。
- **边界**：报告文本里的定性表述由模板生成，不替代人工审阅。

## M5 独立复算门控（independent_recompute_gate）

- **问题**：算错了但没人发现；结论"看起来对"。
- **机制**：`validate.recompute` 从 `clean_table.csv` 重新计算：行数、每个数值列均值（容差 1e-4）、前 3 个检验统计量（用 scipy 重跑同一种检验，容差 1e-3）、首个相关对（Pearson 重算，容差 1e-3）；任一不一致 → `recompute.passed=false` 且 `status` 自动降级 `partial` 并写 `limits`。
- **证据**：`result.json:recompute.items / mismatches / passed`；`checks` 的 `code_run_and_recompute` 项。
- **边界**：复算只覆盖可确定重算的关键数字（均值/统计量/相关/行数），不重算所有派生字段。

## M6 降级不崩溃状态机（degrade_not_crash_status_machine）

- **问题**：空表、缺列、类型不符、除零、编码错误、坏 SQLite、契约缺口、依赖缺失——任何一类都让整条链断掉，连部分结果都没有。
- **机制**：每个阶段独立 try/except；结构化记录 `anomalies{type,severity,detail,handling}` / `errors` / `uncertainties` / `limits`；状态机 `success → partial → failed`，`failed` 也写出最小 `result.json`（`case_id/status/summary/errors/skill`）。
- **证据**：`tests/run_tests.py` 覆盖空表（t4）、GBK 编码（t5）、常量列（t6）、类型不符（t1）、坏 SQLite（t7）、缺 case.json（t8）；`result.json:anomalies / limits / errors`。
- **边界**：失败时只保证"部分结果 + 原因"，不保证所有分析都完成。

## M7 一站式证据与体积控制（evidence_digest_and_volume_control）

- **问题**：评测/审阅上下文有限，产物散落或被截断后看不到关键证据。
- **机制**：`result.json` 顶层按重要性排序（case_id/status/summary 在最前）；`evidence_index`（ev01–ev12）把每条证据定位到文件/JSON 字段；`artifact_volume` 统计文本体积与文件数（阈值 300KB / 40 文件，超出 warn）；stdout 仅 ≤10 行；图注与图数据表让 judge 不依赖看图也能核验。
- **证据**：`result.json:evidence_index / artifact_volume`；`manifest.json:volume`；`checks` 的 `artifact_volume` 项。
- **边界**：体积阈值是经验值；超限仅 warn 不截断。

## 与"基础 Agent 直接写代码"的差异（可验证）

| 差异点 | 基础 Agent 常见 | 本 Skill | 可核验位置 |
| --- | --- | --- | --- |
| 契约字段 | 漏字段/结构不一 | 回显 + 精确/模糊映射 + gap 记录 | `contract_check` / `contract_gaps` |
| 清洗审计 | 口头描述 | 规则表 + 行数账本 + 样本行号 | `cleaning.*` |
| 检验选择 | 直接 t 检验 | 前提检查 + 方法选择理由 + BH + 效应量 | `stats.tests[]` |
| 报告数字 | 手写 | 从 result 渲染 + 复算门控 | `report.md` / `recompute` |
| 异常 | 断掉或静默 | 10 类识别→处置→记录→继续 | `anomalies` / `tests` |
| 体积 | 不可控 | 一站式 result + 体积检查 + 短 stdout | `artifact_volume` |
