# SUBMISSION — 科研多步骤数据分析 Skill（weekly-skill）

> 题目：`agent-6aefb2fd` · 作品：`weekly-skill` v1.1.0 · GitHub：https://github.com/Bitviwa/multistep-data-analysis-skill

## 好任务：这道题解决什么真实问题，为什么值得做

科研人员拿到的往往不是一道干净的编程题，而是一批原始表格加一句需求：缺失值和重复记录怎么处理、几个分组之间有没有差异、结果该画成什么图、最后能不能给一份能放进组会材料的说明。真实形态是多步骤编排——**导入 → 清洗 → 统计 → 可视化 → 报告**，每一步依赖上一步的产物，任何一步口径走偏，后面的数字和图形就整体失真。

现有 Agent 在这条链上的典型失败是：任务边界不清（不知道读哪张表、算哪一列）、输入输出不固定（换一份同结构数据就跑不动）、过程不可复核（只剩结论和截图）、关键证据缺失（清洗掉多少行、按什么规则筛的、异常值怎么定都说不清）、失败后无法定位只能从头再来。

这道题值得做，因为它把"**可复核**"变成硬要求：每个案例必须返回结构化结果（输入标识、主结果、证据/来源定位、运行状态、不确定性），并保留原始快照、规则表、日志、代码和版本。做出来的不是一个一次性分析脚本，而是一个能迁移到其它表格/SQLite 数据的**确定性分析流水线 Skill**。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出和适用条件

**一条命令**（Agent 只需照做，不需要自己写分析代码）：

```bash
python3 /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
```

**关键流程**（单进程、确定性、无网络、无 LLM 调用）：

1. **ingest**：递归扫描 `case.json`（任意结构）与 `task.md`，抽取任务文本、数据路径、`output_contract`、`evidence_scope`、字段字典；扫描 `/input` 全部文件；CSV/TSV 多编码回退 + 分隔符/表头嗅探；SQLite 只读自省（表/列/空值/样本）；自动选主表（case 指定 > 行数最多 > 最大 DB 表）。
2. **clean**：列名清洗 → 精确重复行去重（keep first）→ 类型强制 → 缺失统计（数值列 ≤5% 且 n≥20 中位数填补，其余保留并报告）→ IQR 异常值**标记不删除** → 常量/全空列记录；每步写入 `row_ledger` 与 `rules_applied`。
3. **stats**：描述统计；目标列检测（名称/字典/任务文本启发式；数字编码的少类别自动视为类别）；Shapiro-Wilk + Levene 前提检查 → Student t / Welch t / Mann-Whitney / ANOVA / Kruskal-Wallis；效应量 + BH 多重比较校正；数值目标做相关 + OLS 回归；有 sklearn 时做确定性基线分类（70/30，random_state=42）。
4. **figures**：按数据形态选图（直方图网格、分组箱线图、相关热图、散点+回归线、混淆矩阵），每图带数据表 CSV 与图注（轴/聚合/误差/n）。
5. **sqlite**：每库 schema、空值计数、数值摘要、类别计数、样本行；执行任务文本中明确的 SELECT（只读守卫，拒绝写操作），失败记录错误。
6. **contract + report + validate**：解析并回显 `output_contract`（dict/list/str），逐字段满足，算不出写 `null` + `contract_gaps` 原因；`report.md` 由 `result.json` 渲染（数字同源）；从 `clean_table.csv` 独立复算均值/检验统计量/相关并比对（容差 1e-4/1e-3）；体积检查；不通过自动降级 `status=partial`。

**输出**（`/app/output`）：`result.json`（一站式：`case_id`、`status`、`summary`、`output_contract_echo`、`contract_check`、`findings`、`checks`、`stats`、`figures`、`tables`、`cleaning`、`sql`、`data_dictionary`、`anomalies`、`uncertainties`、`sources`、`evidence_index`、`recompute`、`manifest`、`limits`、`skill` + 契约字段）、`report.md`、`manifest.json`、`clean_table.csv`、`raw_snapshot.json`、`rules_applied.json`、`row_ledger.json`、`data_dictionary.json`、`stats_results.json`、`sql_results.json`、`task_profile.json`、`figures/index.json` + `fig*.png` + `fig*.csv`。

**适用条件**：表格（CSV/TSV/TXT/Excel）与 SQLite 数据的多步骤分析案例；`case.json` 结构任意（缺失也能跑，`status=partial`）。
**不适用**：PDF/图像/纯文本抽取、时间序列预测、深度学习、因果推断、需要联网或人工标注的任务（见 `references/BOUNDARIES.md`）。

## 好效果：有无对比（与基础 Agent / 原始方案对照），效果如何

平台会自动运行"不加载 Skill 的基础 Agent"与"加载本 Skill 的 Agent"两组对照；这里只描述**机制差异**与**可核验的产物差异**（不编造分数；本地自测记录见 `references/SCORING_ALIGNMENT.md`）。

| 维度 | 基础 Agent 常见表现 | 加载 weekly-skill 后 | 证据位置 |
| --- | --- | --- | --- |
| 输入边界 | 需要猜表/列，case.json 结构一变就改代码 | 递归扫描 + 多别名 + 编码/分隔符/表头嗅探 + SQLite 自省，一条命令通吃 | `task_profile.json`、`result.json:data_dictionary` |
| 清洗可审计 | 说"已清洗"，但删了多少行、按什么规则说不清 | 规则表 + 行数账本 + 异常值只标记不删除 + 类型不符计数 | `result.json:cleaning.rules_applied / row_ledger` |
| 统计口径 | 直接跑 t 检验，不检查前提、不做多重比较校正 | Shapiro + Levene 门控选检验，效应量 + BH 校正，逐条写明理由 | `result.json:stats.tests[].assumptions / method_rationale` |
| 图表 | 图与数据脱节，无图注/无数据表 | 每图带数据表 CSV + 图注（轴/聚合/误差/n）+ 图型按数据形态选 | `figures/index.json`、`figures/fig*.csv` |
| 报告数字 | 手写数字，可能和结果对不上 | 报告由 `result.json` 渲染；独立复算不一致自动降级 status | `report.md`、`result.json:recompute` |
| 契约字段 | 经常漏 `result.json` 或 `output_contract` 字段 | 契约回显 + 逐字段满足 + gap 显式记录 | `result.json:output_contract_echo / contract_check / contract_gaps` |
| 异常处理 | 出错就断，或静默吞掉 | 10 类异常：识别 → 处置 → 记录 → 继续，先保住部分结果 | `result.json:anomalies / limits`、`tests/run_tests.py`（26 项断言全过） |
| 可复跑 | 依赖手工步骤/个人路径 | 无随机、无网络、无绝对路径写死；重复运行结果一致（幂等） | `manifest.json`、本地 3 模拟案例 × 2 次运行一致 |

**本地自测**（合成数据，非官方案例）：3 个模拟案例（回归 / 三组比较 / SQLite+分类，覆盖 dict/list/str 三种 `output_contract` 形态）全部 `status=success`、契约完整、复算通过、两次运行结果一致；`tests/run_tests.py` 31/31 通过（含空表、GBK 编码、常量列、类型不符、坏 SQLite、缺 case.json）。
