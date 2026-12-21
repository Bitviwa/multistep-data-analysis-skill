# PROTOCOL — 清洗规则、统计口径与复算公式

本文件说明 `scripts/` 中实际执行的规则、阈值与公式（与代码同版本 v1.0.0）。

## 1. 读取与嗅探（ingest.py）

- **编码回退顺序**：`utf-8-sig → utf-8 → gb18030 → gbk → latin-1 → utf-8-replace`；`raw_snapshot.json` 与 `task_profile.json` 记录实际编码。
- **分隔符嗅探**：在 `, \t ; |` 中按"首行计数 × 1000 + 前 10 行一致行数"打分取最大；`.tsv` 固定 `\t`。
- **表头判定**：首行中数值可转换比例 ≥ 50% → 视为无表头，列名 `col_1..col_n`；否则首行为表头。
- **列名清理**：strip 空白/引号；空列名 → `col_i`；重名 → 追加 `_2`、`_3`。
- **列类型推断**：非空值中数值可转换比例 ≥ 0.8 → `numeric`；唯一值 ≤ 20 且 < 非空数 → `categorical`；否则 `text`；全空 → `empty`。
- **路径解析**：`case.json` 任意字符串中形如路径的值（含 `/`、`\` 或已知扩展名），依次尝试绝对路径、`/input/` 前缀剥离后相对 `input_dir`、相对 case 目录。
- **主表选择**：case 明确指定的数据文件 > 行数最多的 CSV/TSV/XLSX > 行数最多的 SQLite 表。
- **SQLite**：URI `file:<abs>?mode=ro` + `PRAGMA query_only=ON`；`sqlite_master` 列表；`PRAGMA table_info` 列类型/非空/主键；逐列 `COUNT(*) WHERE col IS NULL`；样本 5 行。

## 2. 清洗规则（clean.py）

| 规则 | 名称 | 逻辑 | 记录 |
| --- | --- | --- | --- |
| C1 | `column_name_strip` | 列名 strip；重命名映射 | `rules_applied.C1.renamed` |
| C2 | `drop_exact_duplicates` | 全列值（strip 后）完全相同的行去重，`keep='first'` | `rows_removed`、样本行号 |
| C3 | `type_coercion` | numeric 列：可转 float 则转，否则置缺失并计 `type_mismatch`；文本列 strip，空串 → 缺失 | 每列 mismatch 计数 |
| C4 | `missing_values` | numeric 列：`0 < missing_ratio ≤ 0.05` 且 `n ≥ 20` → 中位数填补；其余缺失保留并在分析时逐列忽略 | `missing_stats`、`imputed` |
| C5 | `outlier_flag_iqr` | `lo = Q1 − 1.5·IQR`，`hi = Q3 + 1.5·IQR`；只计数不删除；`IQR=0` 或唯一值 ≤1 → `constant` | 每列 `below/above/flagged/constant` |
| C6 | `empty_columns` | 全缺失列记录并排除出分析 | `anomalies: empty_columns` |

分位数使用线性插值（等价 numpy `linear`）；标准差为样本标准差（ddof=1）；偏度/峰度为总体矩（峰度报告超额峰度）。

## 3. 统计口径（stats.py）

### 3.1 目标列检测（启发式，按得分排序）

- 字段字典 `role=target`：+5；`role=target_candidate` 或列名命中 `target/label/class/species/outcome/response/grade/quality/diagnosis/result/y`：+3/+2；任务文本提及：+1；任务文本在 `predict/target/label/classif/regress/预测/目标/分类/回归/因变量` 附近 60 字符内提到：+3；最后一列 +0.5（平局偏向 UCI 惯例）。
- 最高分 < 1 → 无目标，转探索性分析（`uncertainties` 记录）。
- numeric 列但唯一值 2–10 → 视为**类别目标**（数字编码类别，如 `class ∈ {1,2,3}`）。
- 其余 numeric 目标 → 回归目标。

### 3.2 描述统计

数值列：n、missing、mean、std(ddof=1)、min、Q1、median、Q3、max、skew、kurtosis、unique。
类别列：n、missing、unique、top、top_count、counts（前 10）。

### 3.3 组间比较（目标为类别，2–10 组）

对每个数值特征（≤20 个）：

1. 每组 n ≥ 3，否则跳过并记录 `skipped`。
2. **前提检查**：每组 Shapiro-Wilk（3 ≤ n ≤ 5000，alpha=0.05）；Levene（median-centred）检验方差齐性（alpha=0.05）。
3. **检验选择**：
   - 2 组：正态且方差齐 → Student t；正态方差不齐 → Welch t；否则 Mann-Whitney U（two-sided）。
   - >2 组：正态且方差齐 → one-way ANOVA；否则 Kruskal-Wallis。
4. **效应量**：Cohen's d（2 组，pooled SD）；eta² = SSB/SST（ANOVA）；epsilon² = (H − k + 1)/(n − k)（Kruskal）。
5. **多重比较**：Benjamini-Hochberg 校正（按特征族），`significant = p_adj < 0.05`。
6. 每条检验记录 `assumptions` 与 `method_rationale`。

### 3.4 数值目标：相关 + 回归

- 相关：目标正态（Shapiro p>0.05）→ Pearson，否则 Spearman；同时报告两者；p 值来自 scipy；BH 校正。
- 回归：OLS（正规方程 + 高斯消元；系数、标准误来自 `mse·(XᵀX)⁻¹` 对角、t 值、t 分布 p 值；R²、调整 R²、残差标准差；完整案例）。设计矩阵奇异时返回 `skipped`。

### 3.5 基线分类（可选，需 scikit-learn）

目标为 2–20 类、完整样本 ≥ 30：70/30 分层切分（`random_state=42`）；样本 ≥ 80 用 LogisticRegression(max_iter=2000)，否则 KNN(k=3)；报告 accuracy、macro F1、混淆矩阵。仅作参考，不做调参。

### 3.6 相关矩阵

数值列（≤12 列）两两 Pearson r；`top_pairs` 按 |r| 排序。

## 4. 图表口径（viz.py）

| 图 | 图型 | x / y | 聚合 | 误差表示 |
| --- | --- | --- | --- | --- |
| fig1 | 直方图网格 | value / count | 分箱（√n，5–20 箱） | 无 |
| fig2 | 分组箱线图 | 目标组 / value | 每组分布 | 箱=IQR，须=1.5·IQR |
| fig3 | 相关热图 | feature / feature | 成对 Pearson r（成对完整） | 无 |
| fig4 | 散点+回归线 | 特征 A / 特征 B | 原始对（展示最多 300 点等距抽样） | 无 |
| fig5 | 混淆矩阵 | 预测 / 真实 | 计数 | 无 |

每图输出：PNG（80 dpi）+ 数据表 CSV + `figures/index.json` 条目（title/type/png/data/caption/n/encoding）。标题与轴标签用英文（容器无中文字体也可渲染）。

## 5. 复算与门控（validate.py）

- **均值**：从 `clean_table.csv` 重算，与 `stats.descriptive.numeric[c].mean` 比较，容差 1e-4（相对）。
- **检验统计量**：对前 3 个检验用 scipy 重跑同一种检验，比较统计量，容差 1e-3（相对）。
- **相关**：`top_pairs[0]` 用 Pearson 重算，比较矩阵值，容差 1e-3。
- **行数**：`cleaning.quality.n_rows` 与清洗表行数相等。
- 任一不一致 → `recompute.passed=false`，`status` 从 `success` 降级为 `partial`，并在 `limits` 写明。
- **契约**：`contract_check.complete`（必填字段全部存在且非 null）为 false → 降级 `partial`。
- **体积**：文本产物 ≤ 300KB、文件数 ≤ 40，超出记 warn（不降级）。

## 6. 状态机

- `success`：主表加载成功、无 high 级异常、无阶段错误、契约满足、复算通过。
- `partial`：任一 high 级异常 / 阶段错误 / 契约缺口 / 复算不一致（`limits` 与 `anomalies` 列明）。
- `failed`：无主表或 0 行；仍写出最小 `result.json`（`case_id`、`status`、`summary`、`errors`、`skill`）。
