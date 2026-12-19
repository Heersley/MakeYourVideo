---
name: produce-episode
description: >-
  Orchestrates end-to-end single-window silent science video production in
  MakeYourVideo (evergreen_vibe). Use when the user wants to start a new
  episode, discuss topic/facts/beats/visual plan, hand off to Render, review
  preview/full artifacts, request revisions, or finalize delivery in one
  conversation without manually switching chats.
---

# 单片生产

主对话负责策划、沟通和签字登记。先读[项目约定](../../../AGENTS.md)、[视听规范](../../../docs/STYLE_B_SILENT_VIBE.md)、[选题模板](../../../docs/prompt.md)和[操作手册](../../../docs/PRODUCTION.md)。下文命令使用 `python -B tools/episode.py`（虚拟环境用 `.venv\Scripts\python.exe`）和单期目录 `$ep`。接手已有任务先查 `status $ep`，按有效签字、开放意见和证据继续，已完成的步骤不重复。

## 按指令确定范围

- 先讨论或先看分镜时，给出所需内容后停下。未指定选题且上下文无法确定时不猜题。
- 只写策划时，完成下方策划与校验后给方案链接，不启动制作。
- 已要求直接制作或按方案开工时，复用已确认的内容，核查通过后直接制作样片。无需重复确认。遇到事实冲突、授权不明或影响创作方向的未决问题时说明影响，先解决再继续。

## 策划与校验

1. 按项目约定核查一手来源、数值推导、物理隐喻和素材许可（参考[示例事实文件](../../../examples/diameter/facts_and_sources.md)），先核查再写方案。删去无法核实的内容并告知导演。
2. 确定本期视觉主题、色板、版式、逐幕演法与主句，通读检查逻辑。按档案预验算总时长、字数、阅读窗、空拍、停顿、硬切、音效和高潮对齐。长题材按需用 `long`，单幕例外按手册登记。使用自备且获授权的配乐时，先按[配乐说明](../../../assets/bgm/README.md)分析节拍。
3. 在 `$ep`（`output/evergreen_vibe/YYYY-MM-DD/NN_主题/`）保存 `facts_and_sources.md`、`beats.json`、初始 `src/manifest.json` 和 `src/plan.md`。方案包含上述设计、相关常量、随机种子、音色和例外理由。校验分幕与清单的 Schema 及时间轴一致性。无磁盘权限时仅提供可保存的方案正文并说明限制。

## 制作样片

在支持子 Agent 编排的客户端中（如 Antigravity），用 `invoke_subagent` 指定 `TypeName="self"`、`Model="inherit"`、`Workspace="inherit"`。Render 和 Verifier 各用独立上下文，只传相应手册路径、单期绝对路径和当前任务，不传策划聊天记录。

1. 启动 `Role="Render"`，按 [Render 手册](../render-episode/SKILL.md) 完成样片与自检，等待审片。保留 `conversationId` 供后续 `send_message` 使用。等待系统推送结果，不轮询子任务。
2. 核实 `src/review/preview_qc.json` 的 `passed`、`stageAudit` 和关键指标，检查目视结论。未通过或有裁切、重叠等缺陷时先返修。只向导演说明有影响的问题，不转发内部回执。

## 样片确认 review

提交 `src/review/preview.mp4` 和 `src/review/review_board.html` 两个链接。指出需复核的创作选择和节奏例外，停等导演原话。

- 要求修改时走下方返工流程。只有明确通过本版样片，才执行 `approve $ep --gate review --note '<导演原话>'`。
- 登记成功后用 `send_message` 通知原 Render 执行 `ship`。签字失败或失效时不得制作成片。

## 成片确认 delivery

1. `ship` 成功后启动新的 `Role="Verifier"`，按[复检手册](../verify-episode/SKILL.md)只读复检。未通过则保留失败状态，修复后重新复检。
2. 通过后提交 `<主题>.mp4` 与交付目录两个链接，停等导演原话。明确采纳后才执行 `approve $ep --gate delivery --note '<导演原话>'`。确认 `status.nextGate` 为 `done` 再简报交付结果，结束本期。

## 返工与恢复

- 事实、数值、隐喻或分幕有变，由主对话先同步事实档案、分幕、方案及相关清单。画面、镜头、排版和声音交 Render 修改。
- 按操作手册用 `handoff` 记录导演原话、范围、保护项和实际证据，用 `send_message` 发给同一 Render。仅在原会话不可用时新建 Render 接手磁盘记录。
- 核对 `resolve` 证据及签字有效性。内容变化导致 `review` 失效时重新提交样片。仅混音增益调整且母版和审批摘要相符时可按手册复用母版。
- 跨期共性问题保留复现输入、预期和实测结果，另开维护会话修复并回归。
