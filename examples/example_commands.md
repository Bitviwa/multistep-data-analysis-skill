# 最小调用示例（命令）

> **示例**：使用 `examples/example_data.csv`（合成 12 行小数据），不是官方案例。

## 1. 评测环境（标准用法）

```bash
SKILL=/skills/weekly-skill

python3 $SKILL/scripts/run_pipeline.py \
  --case /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
```

## 2. 本地最小示例（在本目录下运行）

```bash
cd <repo-root>

python3 scripts/run_pipeline.py \
  --case examples/example_case.json \
  --task examples/task.md \
  --out /tmp/weekly_example_out \
  --work /tmp/weekly_example_work \
  --input-dir examples

# 查看结果
python3 -c "import json;d=json.load(open('/tmp/weekly_example_out/result.json'));print(d['status'], d['summary'])"
```

## 3. 自测（26 项断言，运行时生成合成 fixture）

```bash
python3 tests/run_tests.py
```

## 4. 版本检查

```bash
python3 scripts/run_pipeline.py --version
# weekly-skill 1.0.0
```

## 5. 说明

- `--task` 指向不存在的文件也可以：任务文本会从 `case.json` 里抽取。
- `--input-dir` 默认为 `/input`；本地示例里指向 `examples/` 以便解析相对路径。
- `--out` 指向空目录即可复现；脚本无随机、无网络、无 LLM 调用。
