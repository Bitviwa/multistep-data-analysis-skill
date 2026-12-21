# SCORING_ALIGNMENT — 16 评分点 → 证据位置对照 + 本地自测记录

> 仅对照题面评分维度与作品证据，**不声明任何官方分数**（分数以平台评测为准）。

## 1. 实际效果（40）

| 评分点 | 分值 | 本作品的证据位置 |
| --- | --- | --- |
| 任务完成度 | 15 | `result.json` 五段串通：`cleaning`（清洗）→ `stats`（分析）→ `figures`（可视化）→ `report.md`（报告）→ `tables`/`sources`（导入）；`manifest.json` 记录同一进程同一运行的产物哈希与阶段耗时；`evidence_index` ev01–ev12 串起全链 |
| 结果正确性 | 15 | `stats.tests[].assumptions`（Shapiro/Levene）+ `method_rationale`；`stats.regression`（系数/SE/t/p/R²）；`stats.correlations`；`recompute`（从 `clean_table.csv` 独立复算均值/检验统计量/相关并比对，容差 1e-4/1e-3）；`cleaning.rules_applied` 与实际执行同源 |
| 结果完整性 | 5 | `checks` 覆盖缺失值/异常值/重复记录/统计假设/图表选择/代码运行/数据库字段/契约/复算/体积；`output_contract_echo` + `contract_check`（必填字段全覆盖）；`figures` 每图带数据表；`sql` 覆盖表/列/空值/查询 |
| 结果可核验性 | 5 | `sources[].sha256`（输入哈希）、`manifest.json`（每个产物大小+sha256）、`recompute.items`（逐项复算值）、`row_ledger`（每步行数）、`evidence_index`（定位到文件/JSON 字段）、重跑命令写入 `report.md` §8 |

## 2. 使用增益（25）

| 评分点 | 分值 | 本作品的证据位置 / 机制 |
| --- | --- | --- |
| 质量增益 | 15 | 固定流程产出：契约满足器（`contract.py`）、前提门控检验（`stats.py`）、行数账本（`clean.py`）、复算门控（`validate.py`）、10 类异常处理（`anomalies`/`limits`）、图表数据表（`figures/*.csv`）——这些是"基础 Agent 自由发挥"时通常不齐的 |
| 效率增益 | 5 | 一条命令端到端（Agent ≤3 步：读 SKILL.md → 跑命令 → 读 `result.json` 摘要）；无人工改代码/补字段；stdout ≤10 行；单案例 < 2 秒（合成规模） |
| 增益可验证性 | 5 | `SUBMISSION.md` "好效果"对照表（维度→基础 Agent 常见表现→本 Skill→证据位置）；`result.json:skill.mechanisms` 列 7 个机制；`skill.self_check` 快照；平台自动跑 2 条件 × 3 重复对照 |

## 3. 创新增益（15）

| 评分点 | 分值 | 本作品的证据位置 / 机制 |
| --- | --- | --- |
| 新增能力 | 5 | M1 契约驱动自动对齐（未见过的 `output_contract` 字段名也能语义映射 + 回显 + gap 记录）；M7 一站式证据 + 体积控制；SQLite 只读自省 + 任务 SQL 抽取执行 |
| 方法改进 | 5 | M2 行数账本（规则即执行日志，异常值只标记不删除）；M3 前提门控检验 + BH + 效应量；M5 独立复算门控（不一致自动降级 status）；M6 降级不崩溃状态机 |
| 创新证据 | 5 | `references/PROTOCOL.md`（公式/阈值/规则与代码同版本）；`references/CASE_ADAPTATION.md`（形态矩阵 + 降级矩阵）；`result.json:skill.mechanisms`（问题→机制→证据）；`tests/run_tests.py` 31 项断言；`CHANGELOG.md` |

## 4. 可靠体验（10）

| 评分点 | 分值 | 本作品的证据位置 |
| --- | --- | --- |
| 调用与易用性 | 3 | `SKILL.md` frontmatter（`name: weekly-skill`、description 含触发场景）+ TL;DR 一条命令 + 自检清单；`README.md` 快速开始；`examples/example_commands.md` |
| 运行稳定性 | 4 | 无随机/无网络/无 LLM 调用；固定 `random_state=42`；3 个模拟案例各跑 2 次 `result.json` 一致（幂等）；无绝对路径写死（`Path(__file__)` 自定位）；Excel/编码/SQLite 多形态 |
| 异常处理 | 3 | `SKILL.md` 异常表（10 类）+ `references/CASE_ADAPTATION.md` 降级矩阵；`tests/run_tests.py` 覆盖空表、GBK 编码、常量列、类型不符、坏 SQLite、缺 case.json；`anomalies`/`limits`/`errors` 结构化记录 |

## 5. 生态贡献（10）

| 评分点 | 分值 | 本作品的证据位置 |
| --- | --- | --- |
| 文档完整性 | 3 | `README.md`（使用/结构/输入输出/环境/边界/维护）、`SKILL.md`、`references/` 5 篇、`docs/`（字段字典、环境依赖、评分表）、`examples/`、`CHANGELOG.md`、`LICENSE` |
| 资源可复用性 | 4 | `scripts/` 10 个模块可独立调用（`validate.recompute` 等）；`tests/run_tests.py` 运行时生成合成 fixture 可直接复跑；`examples/` 最小调用示例；`docs/scoring_rubric.md` 评分表模板；`docs/field_dictionary.md` 字段字典模板 |
| 分享推广价值 | 3 | `README.md` "复用到别的数据集"（换 `--case` 即可）；`references/PROTOCOL.md` 沉淀可迁移的分析口径；`SUBMISSION.md` 说明真实应用价值与边界 |

## 6. GitHub 公开链接（+5）

- `GITHUB_URL.txt` 第一行：`https://github.com/Bitviwa/multistep-data-analysis-skill`（public，匿名可访问，已用未登录请求验证 200）。
- 仓库根即本提交目录（SKILL.md / README.md / SUBMISSION.md / scripts / references / docs / examples / tests）。

## 7. 本地自测记录（合成数据，非官方评测）

| 项目 | 结果 |
| --- | --- |
| 模拟案例 1（回归，420 行 × 9 列，dict 契约） | `status=success`；去重 1 行、缺失 3 格（2 填补）、IQR 标记 2；R²≈0.84；契约完整；复算 11/11；幂等 ✓ |
| 模拟案例 2（三组比较，150 行 × 5 列，list 契约） | `status=success`；去重 2 行、缺失 1 格；4 个检验全部显著（ANOVA/Kruskal + BH + 效应量）；契约完整；复算通过；幂等 ✓ |
| 模拟案例 3（SQLite + 分类，180 行 × 14 列，str 契约） | `status=success`；`class` 数字编码自动识别为类别；13 个检验（ANOVA/Kruskal）；SQL 17 条（含任务 SQL，返回 3 行）；契约 7 字段完整；幂等 ✓ |
| `tests/run_tests.py` | 31/31 断言通过（含 6 类异常场景、xlsx 标准库回退、模糊契约） |
| 产物体积 | `result.json` 36–76KB；单案例文本总量 < 150KB；文件数 < 30（PNG 除外） |
| 耗时 | 合成案例单次 < 2 秒（Windows / Python 3.13） |

**诚实声明**：以上均为本地合成数据自测，不代表官方三个固定案例的结果；官方评测以平台运行与 judge 评分为准。
