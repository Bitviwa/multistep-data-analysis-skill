# CASE_ADAPTATION — 不同案例形态与降级策略

三个固定案例（UCI Concrete 回归 / Iris 分组 / Wine 分类 + SQLite）的任务书、字段名与 `output_contract` 在评测运行时才出现。本 Skill 不假设任何具体列名/文件名，按以下形态自适应。

## 1. 案例形态与自动行为

| 形态 | 触发信号 | 自动行为 |
| --- | --- | --- |
| 回归（数值目标） | 目标列检测为 numeric 且唯一值 > 10 | 目标相关（Pearson/Spearman + BH）、OLS 回归（系数/SE/t/p/R²/调整 R²）、相关热图、散点+回归线 |
| 分组比较（类别目标） | 目标列为类别，或 numeric 但唯一值 2–10（数字编码类别） | 每特征 Shapiro + Levene → t/Welch/Mann-Whitney/ANOVA/Kruskal；效应量；BH；分组箱线图 |
| 分类（类别目标 + sklearn） | 同上且 sklearn 可用、样本 ≥ 30 | 额外做确定性基线分类（70/30，random_state=42）+ 混淆矩阵图 |
| 无明确目标 | 目标启发式得分 < 1 | 探索性：数值相关矩阵；若有类别列则对其做分组比较（记录为 `exploratory_tests` 或 `tests`） |
| SQLite 伴随 | 存在 `.db/.sqlite/.sqlite3` 或 SQLite 文件头 | 只读自省（表/列/空值/样本）；数值摘要与类别计数查询；执行 task.md 中明确的 SELECT（拒绝写操作） |
| 仅 SQLite 无 CSV | 无表格文件但有 DB 表 | 取行数最多的表作为主表分析 |
| 无表头数据（如 UCI `.data`） | 首行多数可转数值 | 生成 `col_1..col_n` 列名并记录 `no_header_detected` |
| `case.json` 缺失/损坏 | 读不到或 JSON 解析失败 | `case_id` 取文件名；`errors` 记录；仍跑数据文件；`status=partial` |

## 2. `case.json` 结构兼容

- **任务文本**：`task/question/prompt/instruction(s)/description/problem/request/goal/objective/title/query/brief/task_description/analysis_request/research_question`（递归、合并 `task.md`）。
- **数据路径**：任意字符串里的路径（绝对 / 相对 input_dir / `/input/` 前缀剥离）。
- **output_contract**：`output_contract/outputContract/contract/expected_outputs/required_outputs/required_fields/deliverables/expected_artifacts/result_schema/output_schema/output_fields/required_output_fields/output_format/required_output/output_contract_fields`。
- **证据范围**：`evidence/evidence_scope/required_evidence/evidence_requirements/grading_evidence/evidence_required`（写入 `task_profile.json`）。
- **字段字典**：`data_dictionary/dictionary/columns/schema/fields/variables/column_descriptions/field_descriptions/data_schema/column_metadata/field_dictionary/column_info`。
- **约束**：`constraints/limits/rules/requirements/notes`（最多 10 条写入 `task_profile.json`）。

## 3. 降级矩阵

| 缺失/失败 | 降级行为 | 状态影响 |
| --- | --- | --- |
| scipy 不可用 | 跳过假设检验/相关 p 值，保留描述统计与相关 r | `uncertainties`；`status` 不变（若本来 success） |
| matplotlib 不可用 | 只输出图表数据表与图注，`figures[].png=null`、`degraded` 说明 | `uncertainties` |
| sklearn 不可用 | 跳过基线分类（`classification.available=false` + reason） | 无 |
| pandas 不可用 | 跳过 Excel 读取（记录 error），CSV/TSV/SQLite 不受影响 | 无 |
| 无字段字典 | 字段字典完全来自自动推断（`source=inferred`） | `uncertainties: data_dictionary` |
| 无 output_contract | 使用标准结构，`output_contract_echo=null` | `uncertainties: output_contract` |
| 契约字段算不出 | 写 `null` + `contract_gaps` | `status=partial` |
| 复算不一致 | `recompute.mismatches` 列出 | `status=partial` |
| 输出目录不可写 | 回退 `$WORK/output` | `limits` |
| 空表/0 行 | 跳过分析，输出空表与 `failed/partial` | `anomalies: empty_table` |
| 坏 SQLite/表不存在 | 记录 `db_probe_error`/查询 error，继续其它阶段 | `anomalies` |

## 4. 预算与体积（评测约束）

- 执行预算：64 次模型请求 / 900 秒 / 16k tokens 每次响应。本 Skill 的 Agent 只需 1 次读 SKILL.md + 1 次执行命令 + 1 次读 result.json 摘要（≤3 步）。
- 单案例脚本耗时：本地合成案例（420/150/180 行）< 2 秒；1030 行规模预计 < 5 秒。
- stdout ≤ 10 行；`result.json` 本地合成案例 36–76KB；文本产物总量 < 150KB；文件数 < 30。
