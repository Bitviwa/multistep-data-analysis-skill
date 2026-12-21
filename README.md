# multistep-data-analysis-skill

Agent-callable **multistep scientific data analysis** skill for Playground challenge `agent-6aefb2fd` (科研多步骤数据分析 Skill).

> **Status: work in progress.** The full skill package (SKILL.md, scripts, references, examples, tests, SUBMISSION.md) will be pushed to this repository before submission.

## Planned layout

- `SKILL.md` — agent entry point (YAML frontmatter + workflow + exception handling)
- `scripts/` — deterministic pipeline: ingest → clean → stats → viz → sqlite → report → contract → validate
- `references/` — protocol, output contract, scoring alignment, boundaries
- `examples/` — minimal call example (illustrative only, not official case results)
- `tests/` — synthetic fixtures and failure-mode tests
- `SUBMISSION.md` — 好任务 / 好作品 / 好效果
- `GITHUB_URL.txt` — submission link file
