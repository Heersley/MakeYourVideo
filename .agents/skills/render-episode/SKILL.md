---
name: render-episode
description: >-
  Executes the isolated Render engineer workflow for a single evergreen_vibe
  episode in MakeYourVideo from its src/plan.md. Use inside an isolated Render
  subagent (or standalone Render session) to run snapshot, implement Remotion
  visuals, stereo SFX, evidenceScript, preview QC, directed rework, and ship.
---

# 单期制作

首次制作或接手时阅读[项目约定](../../../AGENTS.md)、[视听规范](../../../docs/STYLE_B_SILENT_VIBE.md)、[操作手册](../../../docs/PRODUCTION.md)及本期 `src/plan.md`、`beats.json`、`facts_and_sources.md`、`src/manifest.json`。

下文命令从工程根运行，以 `python -B tools/episode.py` 为前缀（虚拟环境用 `.venv\Scripts\python.exe`）。每次开始先查 `status $ep`。只在本期目录制作，不改公共工具、档案、底座、示例或根素材，不执行 `approve`。事实、分幕与方案冲突或硬性要求无法满足时停止并告知主对话。

## 样片

1. 执行 `snapshot $ep`，核对快照绑定，只从 `src/vendor/vibe/` 相对导入。将基础字体与许可复制至本期 `publicDir/fonts/`。涉及数学内容时按视听规范「数学排版」追加本地字体和许可。
2. 按方案实现 `src/entry.tsx`。`Review` 和 `Cinema` 共用原生坐标、帧时钟和持久舞台。使用 `./vendor/vibe/sfx_engine.py` 生成立体声 WAV，峰值按本期档案设置。
3. 在 `src/evidence/frames.py` 调用 `tools/evidence_kit.py`，填写真实 `cover_frame`、`still_frames`（prop、trail、climax）和 `max_center_offset_px=24`，按需增加 `check(...)`。补全清单中的 `evidenceScript` 等字段。
4. 依次执行 `plan $ep --mode preview`、`preflight $ep --mode preview`、`audit $ep`、`preview $ep`。报错先修复。长任务托管按手册操作。
5. 核验 `src/review/preview_qc.json` 的 `passed`、实际字体和字重、`reading`、`seams`、`lighting`、`centering` 和 `stageAudit`。逐张查看 `prop.png`、`trail.png`、`climax.png`、`phone.png` 和 `preview_contact_sheet.png`，检查每幕裁切、重叠、居中、线宽、手机可读性与画面纯净度。缺陷修复后重跑样片。
6. 确认样片与审片页可用。向主对话返回审片目录、检查结论和需判断的问题，等待审片。明细保留在原报告中。

## 返工

从 `pending` 读取意见 ID、原话、范围和保护项。只改指定内容，复核相邻接缝、阅读窗、片长及保护项。重跑预检、样片和自检。符合手册条件的混音调整可使用 `remix`。按手册用 `resolve` 附真实证据，向主对话返回修改结果、已关闭 ID 和新证据位置。

## 成片

1. 收到主对话通知后，核实 `review` 有效、`nextGate` 为 `delivery` 且 `pending` 为空。否则停止。
2. 执行 `ship $ep --clean-abandoned`。中断或响度超限按手册用 `--work` 续跑，保留真实报告。
3. 核验 `verify`、交付目录七项、`src/final_qc.json` 和 `bgm_mix_report.json`，实看 `cover.png` 与 `contact_sheet.png`。向主对话返回成片路径、六项验收结论和目视记录。
