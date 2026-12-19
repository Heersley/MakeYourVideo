# 单期制作约定

1. 先读[根规则入口](../AGENTS.md)、[操作手册](PRODUCTION.md)和[视听规范](STYLE_B_SILENT_VIBE.md)，再从本期的 `src/plan.md`（如有）、`beats.json`、`facts_and_sources.md` 和 `src/manifest.json` 接手。
2. 每次制作一部片，一集一个独立主会话。策划时核查一手来源、物理隐喻方向、素材授权和分幕，删去无法核实的内容并说明。
3. 主对话负责策划与签字登记，不写单期 Remotion 业务代码、不执行长渲染。支持子 Agent 的客户端按 `.agents/skills/` 由主对话调度隔离的 Render 与只读 Verifier；其他客户端通过 `src/plan.md` 与 `tools/episode.py status` 做跨会话磁盘交接。
4. 源码先执行 `snapshot` 并从本期 `src/vendor/vibe/` 相对导入公共原语；单期渲染上下文禁止修改 `tools/`、`tools/profiles/`、`core/vibe/` 与 `examples/`。按绑定档案生成样片并保留取证，获导演确认 `review` 后才能制作成片。
5. 完成混音、六项验收、独立只读复检与归档后，由导演确认 `delivery`。按实际反馈登记签字和返工记录，严禁代导演签字。
