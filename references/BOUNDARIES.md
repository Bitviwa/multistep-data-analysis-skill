# BOUNDARIES — 适用边界、不适用与已知限制

## 1. 适用

- 表格型科研数据的多步骤分析：数据画像 → 清洗 → 描述统计 → 假设检验/相关/回归 → 可视化 → SQLite 查询 → 报告 → 结果契约对齐。
- 输入形态：CSV / TSV / TXT（含无表头）、Excel（需 pandas）、SQLite（只读）。
- 任务形态：回归、分组比较、分类基线、探索性分析；`case.json` 任意结构（含缺失）。
- 运行环境：Python 3.9+；有/无 numpy、scipy、matplotlib、pandas、sklearn 均可运行（后者按 §3 降级）。

## 2. 不适用

- PDF/扫描件/图像/纯文本正文抽取与 OCR。
- 时间序列预测、生存分析、混合效应模型、因果推断、深度学习/调参。
- 需要联网获取外部数据、调用 LLM、人工标注的任务。
- 超大表（> 50,000 行会被截断并记录 `rows_truncated_to_50000`）与流式/分布式数据。
- 写操作 SQL（INSERT/UPDATE/DELETE/DDL/ATTACH/PRAGMA 等）——只读守卫会拒绝并记录 `rejected_non_readonly_sql`。

## 3. 已知限制

| 限制 | 说明 | 记录位置 |
| --- | --- | --- |
| 目标列检测为启发式 | 依赖列名/字段字典/任务文本；不确定时转探索性分析 | `uncertainties: target`、`stats.target.reason` |
| 缺失值不做复杂插补 | 仅数值列 ≤5% 且 n≥20 中位数填补，其余保留 | `cleaning.missing_stats`、`anomalies` |
| 异常值只标记不删除 | IQR 规则；不提供自动剔除 | `cleaning.outlier_stats` |
| 检验前提自动判定 | alpha=0.05；Shapiro 对 n>5000 不适用（跳过）；不替代人工审阅 | `stats.tests[].assumptions` |
| 回归为 OLS | 不做稳健回归/共线性诊断/VIF | `stats.regression.method` |
| 分类基线为确定性参考 | 70/30 单次切分、不调参、无交叉验证 | `stats.classification.note` |
| 无 scipy | 跳过假设检验与 p 值，仅保留描述统计与相关 r | `uncertainties: scipy` |
| 无 matplotlib | 仅输出图表数据表与图注，`figures[].png=null` | `uncertainties: matplotlib`、`figures[].degraded` |
| 无 pandas | 跳过 Excel 读取 | `anomalies: table_read_failed` |
| 无 sklearn | 跳过分类基线 | `stats.classification.reason` |
| 图表标签英文 | 避免容器缺少中文字体导致乱码 | `figures[].title` |
| `result.json` 体积 | 单案例 36–76KB（合成规模）；超 300KB 仅 warn 不截断 | `artifact_volume` |

## 4. 不做什么（诚实声明）

- 不补造缺失数据、不编造字段含义、不依据领域标签臆测（字段说明仅来自任务提供的字典或自动推断）。
- 不提交预制答案或正式案例输出；`examples/` 与 `tests/` 全部为合成小数据并标注"示例"。
- 不声明任何 benchmark 分数；分数以平台评测为准。
