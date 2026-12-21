# 字段字典（data_dictionary）说明

`result.json:data_dictionary` 与 `data_dictionary.json` 给出主表每一列的字段字典。来源有两类：

1. **任务提供**：`case.json` 的 `data_dictionary / columns / schema / fields / variables / column_descriptions / field_descriptions` 等键（dict、list 或 `name: description` 字符串均可）。
2. **自动推断**：类型（numeric / categorical / text / empty）、缺失数、唯一值数、最小/最大值、样例值、角色（feature / target_candidate / group_candidate / categorical）。

合并后每列结构：

| 键 | 类型 | 说明 |
| --- | --- | --- |
| `name` | str | 列名（数据中的原始列名，已 strip） |
| `dtype` | str | `numeric` / `categorical` / `text` / `empty` |
| `role` | str | `feature` / `target_candidate` / `group_candidate` / `categorical` / `target`（任务指定）/ `unknown` |
| `missing` | int | 原始数据中缺失（空串或 null）的格数 |
| `unique` | int | 非空唯一值数 |
| `min` / `max` | number | 仅数值列 |
| `sample_values` | list | 前 3 个非空样例（截断 60 字符） |
| `source` | str | `task+inferred`（任务提供说明）/ `inferred`（纯推断）/ `task`（任务提到但数据中不存在） |
| `description` / `unit` / `declared_type` / `note` | str | 仅当任务提供时出现 |
| `note` | str | 若为 `described_in_task_but_not_found_in_data`，说明任务描述了该字段但数据中未找到 |

## 模板（可复制到新任务）

```json
{
  "data_dictionary": {
    "sepal_length": {"description": "花萼长度", "unit": "cm"},
    "sepal_width": {"description": "花萼宽度", "unit": "cm"},
    "petal_length": {"description": "花瓣长度", "unit": "cm"},
    "petal_width": {"description": "花瓣宽度", "unit": "cm"},
    "species": {"description": "物种类别（3 类）", "role": "target"}
  }
}
```

`role: "target"` 会被目标列检测优先采用（+5 分）；不写时由列名/任务文本启发式判断。

## 目标列检测（与 `references/PROTOCOL.md` §3.1 一致）

1. `role=target` > `role=target_candidate` / 列名命中目标词 > 任务文本提及 / 任务文本在"预测/目标/分类/回归/predict/target/label"附近提到 > 最后一列（+0.5 平局偏向）。
2. 数值列但唯一值 2–10 → 视为类别目标（数字编码类别）。
3. 最高分 < 1 → 无目标，转探索性分析并在 `uncertainties` 说明。
