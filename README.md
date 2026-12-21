# weekly-skill — 科研多步骤数据分析 Skill

> 面向 Agent（也可被人直接使用）的**多步骤科研数据分析**工作流：**契约驱动 × 行数账本 × 复算校验**。
> 输入一个案例（`/input/case.json` + `/input/task.md` + 表格/SQLite 数据），输出一站式 `result.json`、组会级 `report.md`、图表（PNG + 数据表 + 图注）与完整证据链。
>
> 适用题目：Playground `agent-6aefb2fd`（科研多步骤数据分析 Skill）。版本 v1.1.0。

## 快速开始（评测环境）

```bash
SKILL=/skills/weekly-skill

# 一条命令：读 case.json/task.md -> 定位数据 -> 清洗 -> 统计 -> 出图 -> SQLite -> 报告 -> 校验
python3 $SKILL/scripts/run_pipeline.py \
  --case /input/case.json --task /input/task.md \
  --out /app/output --work /app/work

# 看 stdout 摘要（<=10 行），详细结果在：
#   /app/output/result.json   （一站式结果，先读 status / summary）
#   /app/output/report.md     （组会材料式报告）
#   /app/output/manifest.json （产物哈希 + 运行环境）
```

本地自测（合成小数据，非官方案例）：`python3 tests/run_tests.py`

## 它解决什么问题

科研数据分析的失败往往不在"算错一个数"，而在链条上任何一步的口径漂移都会传到最后：读错表/列、清洗规则说不清、统计前提没检查、图与数据对不上、报告数字与结果不同源、出错后无法定位。本 Skill 把这条链做成**确定性流水线**，并让每一步都留下可复核的证据：

- **契约驱动**：运行时解析 `output_contract`（dict / list / 自然语言字符串均可），回显原契约、逐字段满足，算不出的字段写 `null` + 原因（`contract_gaps`），不静默省略。
- **行数账本**：每条清洗规则记录 rows_before / rows_after / 影响单元格数；重复行按显式规则删除，异常值只标记不删除，缺失值按规则填补或保留并报告——杜绝静默丢数据。
- **统计前提门控**：Shapiro-Wilk 正态性 + Levene 方差齐性决定 Student t / Welch t / Mann-Whitney / ANOVA / Kruskal-Wallis；效应量（Cohen's d / eta² / epsilon²）+ BH 多重比较校正；数值目标做相关 + OLS 回归。
- **数字同源**：`report.md` 的每个数字都由 `result.json` 渲染，不允许手写数字。
- **独立复算**：从 `clean_table.csv` 重新计算均值、检验统计量、相关系数并与 `result.json` 比对（容差 1e-4 / 1e-3），不一致自动降级 `status=partial`。
- **降级不崩溃**：每个阶段独立 try/except；空表、缺列、类型不符、除零、编码错误、坏 SQLite、契约缺口、依赖缺失都会记录并继续，先保住部分结果。
- **体积可控**：`result.json` 一站式（judge/人只读一个文件即可掌握全貌），关键字段靠前；单案例文本产物 < 300KB、文件数 < 40。

## 目录结构

```
SKILL.md                     Agent 主入口（YAML frontmatter + 一条命令 + 异常表 + 自检）
README.md                    本文件（人类使用 / 复用 / 维护）
SUBMISSION.md                提交说明（好任务 / 好作品 / 好效果）
GITHUB_URL.txt               本题作品 GitHub 链接
CHANGELOG.md / LICENSE       版本记录 / MIT 许可
scripts/
  run_pipeline.py            唯一入口：编排 ingest -> clean -> stats -> viz -> sqlite -> contract -> report -> validate -> manifest
  pipeline_lib.py            公共库（可选依赖探测、JSON/文本 IO、数值工具、OLS）
  ingest.py                  读 case.json/task.md、扫描数据、编码/分隔符/表头嗅探、SQLite 自省、字段字典
  clean.py                   规则化清洗 + 行数账本 + 规则表
  stats.py                   描述统计、前提检查、检验、相关、回归、基线分类
  viz.py                     图表选型 + PNG + 图数据表 + 图注（英文标签，无中文字体依赖）
  sqlite_probe.py            只读 SQLite 自省 + 安全探查查询 + 任务 SQL 执行
  contract.py                output_contract 解析 / 语义填充 / 校验
  report.py                  report.md 渲染（数字来自 result.json）
  validate.py                独立复算、契约检查、体积检查、状态门控
references/
  PROTOCOL.md                清洗规则、统计口径、检验选择、复算公式
  OUTPUT_CONTRACT.md         result.json 字段表 + output_contract 适配规则
  CASE_ADAPTATION.md         不同案例形态（回归/分组/SQLite/缺 case.json）与降级
  SCORING_ALIGNMENT.md       16 评分点 -> 证据位置对照 + 自测记录
  BOUNDARIES.md              适用边界、不适用、已知限制
docs/
  field_dictionary.md        字段字典说明（result.json 的 data_dictionary 结构）
  environment.md             环境依赖与安装
  scoring_rubric.md          自评评分表（可复用的评分维度模板）
examples/
  example_case.json          最小调用示例输入（合成小数据，标注示例）
  example_data.csv           示例数据（合成，非正式案例）
  example_output.md          示意输出（示例，非正式案例结果）
  example_commands.md        示例命令
tests/
  run_tests.py               自测：3 类正常形态 + 7 类异常场景（运行时生成合成 fixture）
```

## 输入要求

- `case.json`（任意结构）：任务文本（`task/question/instructions/description/...`）、数据路径（任意字符串里的路径均可）、`output_contract`（`output_contract / contract / required_fields / deliverables / expected_outputs / output_schema ...`）、字段字典（`data_dictionary / columns / schema / fields ...`）、`evidence_scope`、约束。
- `task.md`：案例任务书；可含明确 SQL（```sql 代码块或 SELECT 行）。
- 数据文件：CSV / TSV / TXT（UTF-8/GBK 等自动回退；逗号/制表/分号/竖线自动嗅探；无表头自动识别）、Excel（有 pandas 时）、SQLite（`.db/.sqlite/.sqlite3`，只读 URI `mode=ro` + `PRAGMA query_only`）。
- 缺 `case.json` 也能跑（`case_id` 取文件名，`status=partial` 并在 `errors` 说明）。

## 输出说明（`/app/output`）

`result.json` 顶层字段（按重要性排序，便于截断阅读）：

| 字段 | 内容 |
| --- | --- |
| `case_id` / `status` / `summary` | 案例标识、状态（success/partial/failed）、1–3 句摘要 |
| `output_contract_echo` / `contract_check` / `contract_gaps` | 原契约回显、必填字段覆盖情况、缺口原因 |
| `findings` | 可读结论（每条带 evidence 定位与 value） |
| `checks` | 检查点矩阵：缺失值/异常值/重复记录/统计假设/图表选择/代码运行/数据库字段/契约/复算/体积 |
| `stats` | 目标检测、描述统计、前提检查、检验（统计量/p/p_adj/效应量）、相关、回归、基线分类、方法选择理由 |
| `figures` | 图表索引：图型、PNG、数据表 CSV、图注（轴/聚合/误差/n） |
| `tables` | 主表元信息 + `clean_table.csv` 引用 |
| `cleaning` | 规则表、行数账本、质量摘要、异常值/缺失统计 |
| `sql` | 数据库画像（表/列/空值/样本）+ 探查查询与任务 SQL（含错误记录） |
| `data_dictionary` | 字段字典（任务提供 + 自动推断） |
| `anomalies` / `uncertainties` / `limits` / `errors` | 异常与处置、不确定性、限制、错误 |
| `sources` / `evidence_index` | 输入文件哈希、证据索引（id/类型/说明/定位） |
| `recompute` | 复算明细（checked/passed/mismatches） |
| `manifest` | 产物清单摘要 + 运行环境 + 阶段耗时 |
| `skill` | 名称/版本/机制清单/自检快照 |

## 环境依赖

- 必需：Python 3.9+ 标准库（csv / json / sqlite3 / statistics / math）。
- 可选（有则增强，无则降级）：`numpy`、`scipy`（假设检验 p 值）、`matplotlib`（PNG 图）、`pandas`（Excel 读取）、`scikit-learn`（基线分类）。
- 不联网、不安装包、不调用 LLM。

## 设计要点（相对"基础 Agent 直接写代码"的差异）

1. **契约满足器**：未见过字段名的 `output_contract` 也能自动对齐（语义映射 + 回显 + gap 记录）。
2. **行数账本 + 规则表**：清洗规则与实际执行同源（`rules_applied` 即执行日志），任何删行/填补都可审计。
3. **前提门控的检验选择 + BH 校正 + 效应量**：不是"跑个 t 检验"，而是先检查前提再选方法并写明理由。
4. **复算门控**：独立重算关键数字，不一致自动降级状态——结果自带"可信度开关"。
5. **降级不崩溃**：10 类异常均有识别→处置→记录，任何一类都不会让整条链断掉。
6. **一站式证据 + 体积控制**：`result.json` 首屏即结论与检查点，控制文本体积以适应评测上下文。

## 边界与不适用

- 不做 PDF/图像/纯文本正文抽取；不做时间序列预测、深度学习、因果推断。
- 自动目标列检测是启发式（名称/字典/任务文本），不确定时降级为探索性分析并在 `uncertainties` 说明。
- 统计检验前提按 alpha=0.05 自动判断，不替代人工审阅。
- 缺失值默认策略：数值列缺失 ≤5% 且 n≥20 中位数填补，其余保留并报告（不做复杂插补）。
- 详见 `references/BOUNDARIES.md`。

## 复用到别的数据集

1. 把本目录复制到 `/skills/weekly-skill`（或任意目录，用实际路径替换命令）。
2. 不需要改代码：换 `--case / --task / --input-dir` 即可跑新案例；`case.json` 结构任意。
3. 只想要复算/契约检查：`scripts/validate.py` 的 `recompute()` 可单独调用（见 `references/PROTOCOL.md`）。
4. 想改默认清洗规则：改 `scripts/clean.py` 的规则参数（重复 keep、缺失填补阈值 5%、IQR 1.5 倍），并在 `tests/run_tests.py` 回归。

## 维护与贡献

- 版本策略：语义化版本；`SKILL.md` frontmatter `metadata.version`、`pipeline_lib.SKILL_VERSION`、`CHANGELOG.md` 保持一致。
- 改规则先改 `scripts/`，跑 `tests/run_tests.py`（26 项断言）与 3 个模拟案例回归。
- 已知可扩展点：Excel 依赖 pandas（无 pandas 时跳过并记录）；无 scipy 时跳过检验只做描述/相关；分类基线需 sklearn。

## 来源与声明

- 脚本、规则与文档为本提交原创，仅使用 Python 标准库 + 可选科学栈。
- `examples/` 与 `tests/` 中的数据均为**合成小数据**，仅用于演示接口与自测，**不是官方评测案例，也不是预制答案**。
- 本提交不包含账号凭证、API Key 或平台隐藏测试数据；不编造任何 benchmark 分数。
