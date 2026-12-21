# OUTPUT_CONTRACT — `result.json` 字段表与 `output_contract` 适配

## 1. `result.json` 顶层字段（顺序即重要性）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | str | 案例标识（来自 `case.json` 的 `case_id/caseId/id/name/case`，或 case 文件名） |
| `status` | str | `success` / `partial` / `failed` |
| `summary` | str | 1–3 句摘要（数据规模、清洗影响、主要发现、状态说明） |
| `task_excerpt` | str | 任务文本摘要（≤600 字符） |
| `output_contract_echo` | any | 原 `output_contract` 原样回显（dict/list/str/null） |
| `evidence_scope_echo` | any | 原 `evidence_scope` 回显（评分所需证据范围） |
| `task_questions` | list | 任务问句/编号要求抽取 + findings 最佳匹配作答（`matched=false` 时显式说明） |
| `evidence_scope_echo` | any | 原 `evidence_scope` 回显（评分所需证据范围） |
| `task_questions` | list | 任务问句/编号要求抽取 + findings 最佳匹配作答（`matched=false` 时显式说明） |
| `contract_check` | obj | `{satisfied, complete, required[], present[], missing[], null_fields[]}` |
| `contract_gaps` | list | 契约字段无法计算时的 `{field, reason}`（仅在有缺口时出现） |
| `findings` | list | `{statement, evidence, value}`，最多 10 条 |
| `checks` | list | 检查点矩阵（见 §3） |
| `stats` | obj | `target`、`descriptive`、`tests`、`assumptions`、`correlations`、`target_correlations`、`regression`、`classification`、`method_rationale`、`notes`、`findings` |
| `figures` | list | `{id,title,type,png,data,caption,n,encoding,degraded}` |
| `tables` | obj | `main_table`（名称/行列数/列名）+ `clean_table`（路径/行列/列名/类型） |
| `cleaning` | obj | `rules_applied[]`、`row_ledger[]`、`quality{}`、`outlier_stats{}`、`missing_stats{}` |
| `sql` | obj | `databases[]`（表/列/空值/样本）+ `queries[]`（sql/purpose/rows/columns/sample/error） |
| `data_dictionary` | obj | `{col: {name,dtype,role,missing,unique,min,max,sample_values,source,description?,unit?}}` |
| `anomalies` | list | `{type, severity, detail, handling, ...}` |
| `uncertainties` | list | `{topic, detail, impact}` |
| `sources` | list | 输入文件 `{path,name,ext,size,sha256}` |
| `evidence_index` | list | 证据索引 `{id, type, description, location}`（ev01–ev12） |
| `recompute` | obj | `{checked, passed_count, passed, mismatches[], items[], tolerance, method}` |
| `manifest` | obj | `{n_files, files[], runtime{}, volume{}}`（完整清单见 `manifest.json`） |
| `change_log` | list | 版本/变更记录 |
| `limits` | list | 限制说明（含降级原因） |
| `errors` | list | 运行错误（stage/type/detail） |
| `report` | str | `report.md` 相对路径 |
| `skill` | obj | `{name, version, used, mechanisms[], self_check{}}` |
| `artifact_volume` | obj | `{files, text_files, text_bytes, total_bytes, within_limits}` |

## 2. `output_contract` 适配规则（contract.py）

### 2.1 字段名提取

- **dict**：递归收集标识符键（排除 JSON-schema 噪音：`type/description/items/properties/required/enum/title/default/...`）；若含 `fields/required_fields/properties/required/columns/outputs` 子结构则优先展开。
- **list**：元素为字符串 → 字段名；元素为 dict → 取 `name/field/key/id/column`，否则递归。
- **str**：取第一个冒号之后的部分按 `, ; ， 、 空白` 切分；再收集引号/反引号包裹的标识符；过滤停用词（`include/must/should/contain/fields/keys/result/json/...`）。
- 仍无字段时：从 `task.md` 中 `result.json` 附近 200 字符内的引号标识符补充。
- 去重、过滤噪音、限制为合法标识符 `^[A-Za-z_][A-Za-z0-9_]{0,59}$`。

### 2.2 字段满足（`fill_contract_fields`）

对每个契约字段 `f`：

1. `result` 顶层已有同名且非 null → 满足。
2. 否则查语义映射表 `SEMANTIC`（`norm_key(f)` → getter）；未命中时再走 `FUZZY` 关键词模糊映射（如 `key_insights→findings`、`charts→figures`、`quality_checks→checks`、`db_summary→sql`）。例如：
   - `summary/abstract/conclusion/answer` → `result.summary`
   - `findings/insights/results/key_findings/key_results/analysis` → `result.findings`
   - `figures/charts/plots/visualizations` → `result.figures`
   - `tables/data` → `result.tables`；`stats/statistics` → `result.stats`；`tests` → `result.stats.tests`
   - `sql/queries/database/db` → `result.sql`；`cleaning` → `result.cleaning`；`clean_table/cleaned_data` → `result.tables`
   - `checks/quality/quality_checks/qa` → `result.checks`；`anomalies/issues/errors` → `result.anomalies`
   - `uncertainties/uncertainty` → `result.uncertainties`；`limits/limitations/notes` → `result.limits`
   - `sources/inputs/datasets` → `result.sources`；`evidence/evidence_index/evidence_scope` → `result.evidence_index`
   - `data_dictionary/dictionary` → `result.data_dictionary`；`method/methods/methodology/method_rationale` → `result.method_rationale`
   - `recompute/validation` → `result.recompute`；`manifest` → `result.manifest`；`report/report_path/report_md` → `result.report`
   - `status` → `result.status`；`case_id` → `result.case_id`；`output_contract` → `result.output_contract_echo`
3. 命中 → 写入顶层；未命中 → 写 `null` 并在 `contract_gaps` 记录 `not_computed: no semantic mapping for this field`。
4. 存在任何 gap → `status` 从 `success` 降级为 `partial`，并在 `uncertainties` 追加 `contract_gaps`。

### 2.3 校验（`check_contract`）

`satisfied` = 所有契约字段都出现在 `result` 顶层；`complete` = 且都非 null。结果写入 `contract_check` 与 `checks` 的 `output_contract` 项。

## 3. 检查点矩阵（`checks`）

| id | checkpoint | 状态依据 |
| --- | --- | --- |
| `chk_missing` | `missing_values` | 缺失格数 = 0 → pass；否则 warn（含填补列） |
| `chk_outliers` | `outliers` | IQR 标记数 = 0 → pass；否则 warn |
| `chk_duplicates` | `duplicate_records` | 去重删除行 = 0 → pass；否则 warn |
| `chk_assumptions` | `statistical_assumptions` | 无检验 → not_applicable；有前提不满足 → warn；否则 pass |
| `chk_figures` | `chart_selection` | 有图且带数据表 → pass；无图 → warn |
| `chk_code_run` | `code_run` | 流水线单进程执行 → pass |
| `chk_sql` | `database_fields` | 无 DB → not_applicable；DB 全 ok 且无查询错误 → pass；否则 warn |
| `validate_recompute` | `code_run_and_recompute` | 复算全过 → pass；否则 warn |
| `validate_contract` | `output_contract` | complete → pass；satisfied → warn；否则 fail |
| `validate_volume` | `artifact_volume` | 文本 ≤300KB 且文件 ≤40 → pass；否则 warn |

## 4. 示例（截取，来自本地合成案例自测）

```json
{
  "case_id": "sim-iris-group",
  "status": "success",
  "summary": "输入 iris.csv（150 行 × 5 列），清洗后 148 行（去重删除 2 行，缺失 1 格，IQR 标记异常 0 格）；主要发现：`sepal_length` differs across `species` groups (oneway_anova: statistic=276.5354, p_adj=6.5690e-50, eta_squared=0.7923)",
  "output_contract_echo": [{"name": "summary", "type": "string"}, {"name": "key_findings", "type": "list"}, {"name": "tables"}, {"name": "figures"}],
  "contract_check": {"satisfied": true, "complete": true, "required": ["summary", "key_findings", "tables", "figures"], "present": ["summary", "key_findings", "tables", "figures"], "missing": [], "null_fields": []}
}
```
