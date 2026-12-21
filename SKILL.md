---
name: weekly-skill
description: Multistep scientific data analysis for tabular research cases (CSV/TSV/Excel/SQLite). Use when a task asks to profile, clean, describe, test, visualize, query and report data, and to write result.json containing output_contract fields, evidence and quality checks. Runs a deterministic pipeline (ingest -> clean -> stats -> figures -> sqlite -> report -> validate) in one command.
license: MIT
metadata:
  version: "1.1.0"
  entrypoint: scripts/run_pipeline.py
---

# weekly-skill — 科研多步骤数据分析

## TL;DR（照做即可，不要自己重写分析代码）

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
```

- 若 `/skills/weekly-skill` 不存在，用你读到的这份 `SKILL.md` 所在目录替换（记为 `$SKILL`）。
- 运行后读 `/app/output/result.json` 的 `status` 与 `summary`，把 3–5 行结论复述给用户即可；详细证据都在 `result.json` / `report.md`。
- 默认只打印 ≤10 行摘要；**不要**把 `result.json` 或 `report.md` 整篇读进上下文（需要时按字段读）。
- 脚本是确定性的（无随机、无网络、无 LLM 调用）；重复运行结果一致。

## 何时使用

- 任务给出一个科研数据案例（`/input/case.json` + `/input/task.md` + 数据文件），要求做数据质量检查、清洗、描述统计、假设检验/相关/回归、可视化、SQLite 查询，并产出可复核报告与 `result.json`。
- 数据形态：CSV / TSV / TXT（自动嗅探编码与分隔符、无表头自动识别）、Excel（有 pandas 时）、SQLite（`.db/.sqlite/.sqlite3`，只读）。
- `case.json` 结构任意：脚本递归扫描任务文本、数据路径、`output_contract`（dict/list/str 均可）、`evidence_scope`、数据字典。

## 何时不用 / 边界

- 非表格数据（纯文本、图像、PDF 正文抽取）不在本 Skill 范围。
- 需要联网、外部数据、人工标注、模型微调的任务不适用。
- 本 Skill 不替代人工统计审阅：检验前提按 alpha=0.05 自动判断并记录依据。

## 输入

| 输入 | 说明 |
| --- | --- |
| `/input/case.json` | 任务、数据路径、`output_contract`、字段字典、约束（任意结构；缺失也能跑） |
| `/input/task.md` | 案例任务书（可含要求、约束、明确 SQL） |
| `/input/*.csv|tsv|txt|xlsx` | 数据表（自动选主表：case 指定 > 行数最多） |
| `/input/*.db|sqlite|sqlite3` | SQLite 数据库（只读打开，自省 schema，执行探查查询与任务中明确的 SELECT） |

## 输出（全部写入 `--out`，默认 `/app/output`）

| 文件 | 内容 |
| --- | --- |
| `result.json` | **一站式结果**：`case_id`、`status`、`summary`、`output_contract_echo`、`contract_check`、`findings`、`checks`、`stats`、`figures`、`tables`、`cleaning`、`sql`、`data_dictionary`、`anomalies`、`uncertainties`、`sources`、`evidence_index`、`recompute`、`manifest`、`limits`、`skill`（+ 契约字段） |
| `report.md` | 组会材料式报告（数字全部由 `result.json` 回填） |
| `manifest.json` | 所有产物的大小与 sha256、运行环境、阶段耗时 |
| `clean_table.csv` | 清洗后的分析表 |
| `raw_snapshot.json` / `rules_applied.json` / `row_ledger.json` | 原始快照、清洗规则表、行数账本 |
| `data_dictionary.json` / `stats_results.json` / `sql_results.json` / `task_profile.json` | 字段字典、统计结果、SQL 结果、任务画像 |
| `figures/index.json` + `fig*.png` + `fig*.csv` | 图表索引（图型/轴/聚合/误差/图注）+ 图 + 每张图的数据表 |

`status` 取值：`success`（全部阶段成功、契约满足、复算通过）｜`partial`（有降级/缺口/复算不一致，`limits` 列明）｜`failed`（读不到表格数据，仍写出最小 `result.json`）。

## 流水线（一条命令内部完成）

1. **ingest**：读 `case.json`/`task.md`；扫描 `/input` 所有文件；路径/别名/多编码/分隔符嗅探；SQLite 只读自省；字段字典（任务给的 + 自动推断）。
2. **clean**：列名清洗 → 精确重复行去重（keep first）→ 类型强制 → 缺失统计（数值列 ≤5% 且 n≥20 中位数填补，其余保留并报告）→ IQR 异常值**标记不删除** → 常量/全空列记录。每步写入 `row_ledger` 与 `rules_applied`。
3. **stats**：描述统计；目标列检测（名称/字典/任务文本启发式；数字编码的少类别自动视为类别）；Shapiro-Wilk + Levene 决定 t / Welch / Mann-Whitney / ANOVA / Kruskal-Wallis；效应量（Cohen's d / eta² / epsilon²）；BH 多重比较校正；数值目标做相关 + OLS 回归；有 sklearn 时做确定性基线分类（70/30，random_state=42）。
4. **figures**：按数据形态选图（直方图网格、分组箱线图、相关热图、散点+回归线、混淆矩阵），每图带数据表与图注（轴/聚合/误差/n）。
5. **sqlite**：每库表清单、schema、空值计数、数值摘要、类别计数、样本行；执行任务文本中明确的 SELECT（只读守卫，拒绝写操作）。
6. **contract + report + validate**：解析并回显 `output_contract`，逐字段满足（缺失写 `null` + `contract_gaps` 原因）；`report.md` 由 `result.json` 渲染；从 `clean_table.csv` 独立复算均值/检验统计量/相关并比对（容差 1e-4 / 1e-3）；体积检查；不通过则 `status` 降级为 `partial`。

## 异常处理（不静默、不崩溃）

| 异常 | 识别 | 处置 | 记录位置 |
| --- | --- | --- | --- |
| 空表 / 0 行 | 清洗入口 | 跳过分析，输出空表 | `anomalies: empty_table`，status=partial/failed |
| 缺列 / 列不存在 | 任务要求列不在数据中 | 跳过相关分析 | `anomalies`、`checks` |
| 类型不符（数值列有文本） | 类型强制 | 置缺失并计数 | `anomalies: type_mismatch` |
| 除零 / 常量列 | 方差为 0 | 从相关/检验中排除 | `anomalies: constant_columns` |
| 编码错误 | 多编码回退（utf-8-sig/utf-8/gb18030/gbk/latin-1） | 用可用编码读入 | `raw_snapshot.encoding` |
| SQLite 打不开 / 表不存在 / 语法错 | sqlite3.Error | 记录错误，继续其余阶段 | `anomalies: db_probe_error`、`sql.queries[].error` |
| 输出目录不可写 | OSError | 回退到 `$WORK/output` | `limits` |
| 契约字段算不出 | 契约满足器 | 写 `null` + 原因 | `contract_gaps`，status=partial |
| 复算不一致 | validate | 标记 mismatch | `recompute.mismatches`，status=partial |
| 依赖缺失（scipy/matplotlib/sklearn） | import 探测 | 对应阶段降级，其余照常 | `env_probe.json`、`uncertainties` |

## 自检清单（Agent 交回用户前确认）

1. `result.json` 存在且 `status` 为 `success` 或 `partial`（`partial` 时看 `limits`）。
2. `checks` 覆盖：缺失值、异常值、重复记录、统计假设、图表选择、代码运行、数据库字段、output_contract、复算。
3. `report.md` 存在且数字与 `result.json` 同源。
4. `manifest.json` 列出全部产物哈希。
5. 需要重跑时，命令不变；`--out` 指向空目录即可复现。

## 参考文件（按需读，不要默认全读）

- `references/PROTOCOL.md`：清洗规则、统计口径、检验选择、复算公式
- `references/OUTPUT_CONTRACT.md`：`result.json` 字段表与 `output_contract` 适配
- `references/CASE_ADAPTATION.md`：不同案例形态（回归/分组/SQLite/缺失 case.json）与降级
- `references/SCORING_ALIGNMENT.md`：16 评分点 → 证据位置对照
- `references/BOUNDARIES.md`：适用边界、不适用、已知限制
