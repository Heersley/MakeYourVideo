---
name: verify-episode
description: >-
  Runs an independent, strictly read-only verification audit on a finished
  MakeYourVideo episode before Director delivery sign-off. Use inside an
  isolated Verifier subagent to check tools/episode.py verify, seven delivery
  artifacts, contact_sheet/cover/phone visuals, and fact sources without
  modifying any files.
---

# 成片只读复检

在 `delivery` 签字前，按[项目约定](../../../AGENTS.md)、[视听规范](../../../docs/STYLE_B_SILENT_VIBE.md)与[操作手册](../../../docs/PRODUCTION.md)独立复检。不得新建、修改、移动或删除文件，不渲染、不签字、不运行会写盘的命令。

1. 运行 `python -B tools/episode.py status $ep`。确认 `pending` 为空、`nextGate` 为 `delivery`。
2. 运行 `python -B tools/episode.py verify $ep`。核对 `passed`、媒体 SHA-256、响度、真峰值、硬解对拍和归档档案版本。
3. 按手册核对交付根目录仅有约定七项。检查 `src/plan.md` 和 `src/sfx_only.wav` 均在 `src/` 内。
4. 逐张查看 `cover.png`、`contact_sheet.png` 与 `src/review/phone.png`。检查画面纯净度、居中、裁切、字图避让、手机线宽与对比度。出现数学内容时按「数学排版」核查字体、上下标与缺字回退。
5. 结合 `facts_and_sources.md`、`beats.json` 与 `src/final_qc.json` 核对上屏年份、人名、数值、公式、物理隐喻和档案素材的一手出处与口径。

向主对话返回 `PASS` 或 `FAIL`、实测摘要和三张图的观察。未通过或无法核实的项目逐条注明幕号或文件、证据和处理角色，不自行修改。
