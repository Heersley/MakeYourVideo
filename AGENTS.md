# AGENTS.md — MakeYourVideo 工程入口约定

唯一生产轨道为 `evergreen_vibe`。每张选题卡制作一部原生竖屏（1440×2560、60 fps）无声科普片，使用程序微音效和配乐。

## 1. 工作入口

- 开工先读本文件与[视听规范](docs/STYLE_B_SILENT_VIBE.md)。按[策划模板](docs/prompt.md)接收需求，按[自动生产流](.agents/skills/produce-episode/SKILL.md)执行。使用说明见[单片流程](docs/PROCESS.md)，单期归档约定见[单期制作约定](docs/AGENTS.md)。
- [操作手册](docs/PRODUCTION.md)管理命令、目录和返工证据。[制作档案](tools/profiles/)管理机器参数。依赖按 `package.json`、锁文件、`requirements.txt` 和预检核对，缺项先报告。生产模型须具备强推理、多模态看图（核查静帧/联系表）与子 Agent 编排能力，不绑定特定厂商或版本号。
- 底座快照隔离：单期源码先运行 `python -B tools/episode.py snapshot $ep`，并从本期 `src/vendor/vibe/` 相对导入公共原语；禁止直接 import 仓库根 `core/vibe/`。
- 职责边界：单期渲染上下文禁止修改 `tools/`、`tools/profiles/`、`core/vibe/`、`examples/`；公共基建升级另开独立维护会话并跑通 `tools/tests/` 回归。

### 沟通

- 用自然中文。进度有变化时一句话说清，通常写「正在制作样片」即可。省略角色头衔、派发过程、命令、待办清单和仪式性标题。
- 策划讨论聚焦内容、推理、文案和画面。只要求写方案时给方案链接。已明确要求制作时，策划通过后直接制作样片，无需再次确认开渲。
- 检查通过只说结论。文件清单、技术指标、内部交接和验算明细按需提供。样片默认只给「播放样片」「打开审片页」，终审只给「播放成片」「交付目录」，均用可点击链接。
- 说明影响判断的内容变动、例外、失败、风险和未完成项。遇到问题说清影响、处理进展和需要导演决定的事。收到具体问题或要求详查时直接展开。

## 2. 生产边界

### 2.1 画面、静态 Lint 与渲前体检

- 遵守[视听规范](docs/STYLE_B_SILENT_VIBE.md)的硬性标准。所有公式与变量适用「数学排版」专项规则，包含行内和底部读数。
- `preflight` 通过 [`tools/check_entry.cjs`](tools/check_entry.cjs) 执行 TypeScript 类型检查与 6 项 AST 静态 Lint（硬拦截禁用系统字体 `Microsoft YaHei` / `SimSun` / `SimHei` / `STZhongsong`、未显式设置 `overshootClamping: true` 的 Remotion `spring()` 调用、含数学公式运算符却未配置离线 `Latin Modern Math` / `LM Roman`、缺失字形的预组合上下标 `₀–₉`/`⁻¹` 等、以及免责/防御性角标文案；对 `strokeWidth < 2.5px` 与动态 `spring` 配置报 Warning）。
- `python -B tools/episode.py audit $ep` 可在渲前做全幕 DOM / 接缝 / 阅读窗 / 居中偏移与严格 `stageAudit`（裁切、重叠、2K 读数 `< 40px`）体检；`preview` 会自动先跑该门禁并复用缓存，失败时零帧停机。

### 2.2 事实与素材前置

- 每个上屏年份、研究者、文献、数值、公式都须回溯可点击的一手出处（原始论文、官方文件、公版原著等）并写入 `facts_and_sources.md`；二手来源须明确标注，查不到出处就删掉并告知导演。
- 涉及人物肖像、论文手稿、奖项证书、实物照片等历史档案素材，或使用自备配乐时，在策划定稿前完成来源与授权确认并写入 `facts_and_sources.md`。
- 图形/物理/力学隐喻（如天平轻重、斜面倾斜、杠杆支点、卡爪开合、滚轮进位）方向必须与命题一致；核查结论写入事实档案。

### 2.3 两处强制人工签字

- 只有 `review`（带声样片确认）和 `delivery`（终审采纳）两处签字。均须停等导演明确原话，禁止预签、代签或跳过。`review` 有效后才可执行 `full`、`ship`、`finish`。制作指令不能代替审片。
- 仓内 [`.agents/hooks.json`](.agents/hooks.json) 的 `PreToolUse` 安全钩子对 `episode.py approve` 强制触发宿主 `force_ask` 人工确认，并对 `git gc` / `git prune` 直接 `deny` 拦截。

### 2.4 单片隔离与协作分工

- 每次只制作一部短片（`output/evergreen_vibe/YYYY-MM-DD/NN_主题/`），一集一个独立主对话；严禁在同一长会话连续渲染多条全片，下一期请新开会话。
- **主对话（总控 + Architect）** — [produce-episode](.agents/skills/produce-episode/SKILL.md)：负责策划、事实核查、落盘 `src/plan.md` 与签字登记，不写单期 Remotion 业务代码、不执行长渲染。
- **Render 子 Agent（隔离 `self` 上下文）** — [render-episode](.agents/skills/render-episode/SKILL.md)：读取 `src/plan.md` 与规范，完成 `snapshot`、实现、立体声 SFX、取证、`preview`、定向返工与 `ship`。
- **Verifier 子 Agent（独立只读上下文）** — [verify-episode](.agents/skills/verify-episode/SKILL.md)：交付前执行严格只读 `verify`、目视复核与事实核对。

> 不支持子 Agent 的客户端或网页对话，同样可借助落盘的 `src/plan.md` 与 `tools/episode.py status` 做多会话磁盘交接（见[策划模板](docs/prompt.md)与[单片流程](docs/PROCESS.md)）。

### 2.5 合规提示

- 配乐仅使用无版权 / CC0、代码合成或已获授权的曲目；商单使用 `sfx_only.wav` 搭配已获商用授权的配乐重混。
- Remotion 团队 ≥4 人须购 Company License；不复用真实创作者台标 / 肖像 / 声音。
