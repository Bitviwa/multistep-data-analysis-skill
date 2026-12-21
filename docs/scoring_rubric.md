# 评分表（可复用模板）— 16 评分点自评表

> 模板：把 `证据位置` 换成你项目的真实产物路径/字段，即可用于任何"Skill / 多步骤分析"作品的提交自评。
> 本文件对应 `agent-6aefb2fd`（科研多步骤数据分析 Skill）的 16 个评分点 + GitHub 附加分。

| 维度 | 评分点 | 分值 | 自评要点（满分要求） | 本项目证据位置 |
| --- | --- | --- | --- | --- |
| 实际效果 40 | 任务完成度 | 15 | 导入、清洗、分析、可视化、报告五段在同一环境串通，从原始表到可交回报告 | `result.json`（cleaning/stats/figures/report/tables）、`manifest.json` |
| | 结果正确性 | 15 | 数值、统计口径、图形算对；处理规则与实际执行一致 | `stats.tests[].assumptions/method_rationale`、`stats.regression`、`recompute`、`cleaning.rules_applied` |
| | 结果完整性 | 5 | 题目要求的字段、检查点、产物全覆盖 | `checks`（10 项）、`output_contract_echo/contract_check`、`figures`、`sql` |
| | 结果可核验性 | 5 | 证据链完整到可以重跑 | `sources[].sha256`、`manifest.json`、`recompute.items`、`row_ledger`、`evidence_index` |
| 使用增益 25 | 质量增益 | 15 | 相同输入/权限下，加载后质量稳定提升 | 契约满足器、前提门控检验、行数账本、复算门控、10 类异常处理、图表数据表 |
| | 效率增益 | 5 | 减少人工改代码、补字段、重跑次数、耗时 | 一条命令；Agent ≤3 步；stdout ≤10 行；< 2 秒/案例 |
| | 增益可验证性 | 5 | 公平对照证明改善 | `SUBMISSION.md` 对照表、`skill.mechanisms`、`skill.self_check`、平台 2 条件×3 重复对照 |
| 创新增益 15 | 新增能力 | 5 | 基础 Agent/现有方案不具备或难以稳定实现 | M1 契约驱动对齐、M7 一站式证据+体积控制、SQLite 自省+任务 SQL |
| | 方法改进 | 5 | 步骤编排、检查点设计、失败回退带来实质改进 | M2 行数账本、M3 前提门控+BH+效应量、M5 复算门控、M6 降级状态机 |
| | 创新证据 | 5 | 证明创新点相对已有方案的边界和价值 | `references/PROTOCOL.md`、`CASE_ADAPTATION.md`、`skill.mechanisms`、`tests/run_tests.py`、`CHANGELOG.md` |
| 可靠体验 10 | 调用与易用性 | 3 | 能正确触发和调用，按说明跑完整链 | `SKILL.md` frontmatter + TL;DR + 自检；`README.md`；`examples/example_commands.md` |
| | 运行稳定性 | 4 | 不同数据形态/规模/重复运行持续产出可用结果 | 无随机/无网络/无 LLM；幂等（3 模拟案例 ×2 次一致）；多形态兼容 |
| | 异常处理 | 3 | 空表、列缺失、类型不符、除零、编码错误、DB 失败、权限不足 | `SKILL.md` 异常表、`CASE_ADAPTATION.md` 降级矩阵、`tests/run_tests.py`（6 类异常）、`anomalies/limits/errors` |
| 生态贡献 10 | 文档完整性 | 3 | 使用说明、字段字典、环境依赖、示例、边界、维护信息 | `README.md`、`SKILL.md`、`references/`、`docs/`、`examples/`、`CHANGELOG.md`、`LICENSE` |
| | 资源可复用性 | 4 | 脚本、题集、样例数据、字段字典、评分表可直接部署复跑 | `scripts/`（可独立调用）、`tests/run_tests.py`、`examples/`、`docs/field_dictionary.md`、`docs/scoring_rubric.md` |
| | 分享推广价值 | 3 | 沉淀可迁移的分析流程、案例与真实应用价值 | `README.md` "复用到别的数据集"、`references/PROTOCOL.md`、`SUBMISSION.md` |
| 附加 +5 | GitHub 公开链接 | 5 | 评审无需登录可打开并找到作品 | `GITHUB_URL.txt` → https://github.com/Bitviwa/multistep-data-analysis-skill |

## 使用方式

1. 复制本表到你的项目 `docs/scoring_rubric.md`。
2. 把"证据位置"一列逐条换成你项目里真实存在的文件/字段（必须能被评审打开）。
3. 在 `SUBMISSION.md` 的"好效果"里引用本表与对照结果；**不要**写未经验证的分数。
