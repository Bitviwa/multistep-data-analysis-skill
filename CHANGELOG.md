# CHANGELOG

## v1.1.0 — 2026-12-21

第 1 次提交（72.67 分）后的自诊断加固（无评分日志可读，按"可能丢分点"补强）：

### 新增

- `ingest._read_xlsx_stdlib`：纯标准库 .xlsx 读取（zipfile + XML，支持 sharedStrings/inlineStr/稀疏单元格），pandas 不可用或读取失败时自动回退——防止评测容器缺 pandas/xlrd 时 Excel 案例整案失败。
- `contract.FUZZY`：契约字段**模糊语义映射**（字段名含 finding/insight/conclusion → findings；fig/chart/plot → figures；stat/test/regress → stats；sql/query/db → sql；check/qa/quality → checks；anomal/anomalies → anomalies；uncertain/limitation → uncertainties；dict/field/column → data_dictionary；source/input/file → sources；evidence → evidence_index；report → report；manifest → manifest 等），覆盖未见过的 `output_contract` 字段名。
- `ingest.extract_questions` + `result.json:task_questions`：从任务文本抽取问句/编号要求，用 findings 做 token 匹配并给出最佳作答（无匹配则显式 `matched=false` + note）。
- `result.json:evidence_scope_echo`：回显 `evidence_scope`（评分所需证据范围）。
- `report.md` 增加「0. 一页速览」表、「任务问题与作答」表、「9. 结论与建议」。
- `skill.self_check` 增加 `findings_total / sql_queries_total / task_questions_total / contract_fields_filled / contract_gaps`。
- `docs/design.md`：7 个机制的四段式（问题 → 机制 → 证据 → 边界）创新说明。

### 变更

- 版本 1.0.0 → 1.1.0（`pipeline_lib.SKILL_VERSION`、`SKILL.md` metadata、`README.md` 同步）。

## v1.0.0 — 2026-12-21

首个完整版本（对应题目 `agent-6aefb2fd`）。

### 新增

- `SKILL.md`：Agent 主入口（YAML frontmatter：`name: weekly-skill`、触发场景 description；TL;DR 一条命令；输入输出表；10 类异常处理表；自检清单；参考文件索引）。
- `scripts/`：确定性流水线 10 个模块——`run_pipeline.py`（编排）、`pipeline_lib.py`（公共库/可选依赖探测/OLS）、`ingest.py`（case 解析/数据定位/编码与分隔符嗅探/SQLite 自省/字段字典）、`clean.py`（规则化清洗+行数账本）、`stats.py`（描述统计/前提检查/检验/相关/回归/基线分类）、`viz.py`（图表选型+数据表+图注）、`sqlite_probe.py`（只读自省+安全查询）、`contract.py`（output_contract 解析/语义填充/校验）、`report.py`（报告渲染）、`validate.py`（复算/契约/体积/状态门控）。
- `references/`：`PROTOCOL.md`（规则与公式）、`OUTPUT_CONTRACT.md`（字段表与契约适配）、`CASE_ADAPTATION.md`（形态与降级矩阵）、`SCORING_ALIGNMENT.md`（16 评分点→证据位置+自测记录）、`BOUNDARIES.md`。
- `docs/`：`field_dictionary.md`、`environment.md`、`scoring_rubric.md`。
- `examples/`：最小调用示例（合成小数据，标注示例）。
- `tests/run_tests.py`：26 项断言（3 类正常形态 + 空表/GBK/常量列/类型不符/坏 SQLite/缺 case.json）。

### 修复（开发过程中）

- 修复 `scipy.stats` 导入探测（`importlib.import_module`），假设检验 p 值恢复正常。
- 修复 OLS 标准误：增广矩阵改为 `[XᵀX | I]` 做 Gauss-Jordan 求逆（此前 `[I | XᵀX]` 导致 SE 错误）。
- 修复数字编码类别目标（如 `class ∈ {1,2,3}`）被误判为数值目标的问题。
- 修复字符串型 `output_contract` 把 `include` 误当字段的问题（冒号后切分 + 停用词过滤）。
- 修复 SQLite 文件被重复计入（相对/绝对路径去重）。
- 移除 SQL 查询记录中的 `elapsed_ms` 计时字段，保证 `result.json` 幂等。
- 修复 `main_table.n_rows` 误用列数的问题。

### 已知限制

见 `references/BOUNDARIES.md`。
