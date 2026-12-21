# 环境依赖与安装

## 运行时

- **Python 3.9+**（本地自测用 3.13.14；评测容器由其 `environment/resources.yaml` 决定，通常含科学计算栈）。
- **必需**：标准库 `csv`、`json`、`sqlite3`、`statistics`、`math`、`hashlib`、`os`、`re`、`argparse`。
- **可选（自动探测，缺失则降级）**：

| 包 | 用途 | 缺失时的降级 |
| --- | --- | --- |
| `numpy` | 未强制使用（仅内部数值工具可选） | 纯 Python 数值实现照常 |
| `scipy` | Shapiro-Wilk、Levene、t、Mann-Whitney、ANOVA、Kruskal、相关 p 值、t 分布 | 跳过假设检验与 p 值，保留描述统计与相关 r；`uncertainties: scipy` |
| `matplotlib` | 生成 PNG 图 | 仅输出图表数据表 CSV 与图注；`figures[].png=null`、`degraded` |
| `pandas` | 读取 `.xlsx/.xls` | 跳过 Excel，CSV/TSV/SQLite 不受影响 |
| `scikit-learn` | 基线分类（70/30，random_state=42） | 跳过分类基线；`stats.classification.reason` |

- **不联网、不安装包、不调用 LLM**。

## 安装（如需在本地复现）

```bash
# 仅标准库即可运行；可选增强：
python3 -m pip install numpy scipy matplotlib pandas scikit-learn
```

## 自检

```bash
python3 scripts/run_pipeline.py --version
# -> weekly-skill 1.0.0

python3 tests/run_tests.py
# -> 26/26 checks passed（合成数据，非官方案例）
```

运行后 `manifest.json:runtime.packages` 与 `env_probe.json` 记录实际探测到的包版本；`result.json:manifest.runtime` 为摘要。

## 路径约定（评测环境）

- Skill 安装路径：`/skills/weekly-skill`（SKILL.md 中命令以此为准；若不存在，用 SKILL.md 所在目录替换）。
- 输入：`/input/case.json`、`/input/task.md` 与 `/input` 下的数据文件。
- 工作目录：`/app/work`（中间产物 `env_probe.json`）；输出目录：`/app/output`（全部结果）。
- 脚本自定位：`run_pipeline.py` 用 `os.path.dirname(os.path.abspath(__file__))` 加入 `sys.path`，不依赖当前工作目录。
