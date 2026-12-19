# 单片制作手册

在仓库根目录运行下列命令。环境与示例初始化见[快速上手](../README.md)。制作时遵循[根规则入口](../AGENTS.md)、[单期约定](AGENTS.md)和[视听规范](STYLE_B_SILENT_VIBE.md)。支持子 Agent 的客户端按[自动生产流](../.agents/skills/produce-episode/SKILL.md)执行；跨会话接手从磁盘记录继续。下文 `$python` 指安装了依赖的 Python 3.12.4，`$ep` 指本期目录。

程序只强制两处人工签字：`review`（带声样片确认，签后放行 `full` / `ship`）与 `delivery`（终审采纳）。`status.nextGate` 依次为 `review` → `delivery` → `done`。

## 目录与交付七件

每期目录为 `output/evergreen_vibe/YYYY-MM-DD/NN_主题/`，同日两位编号递增。可从[圆周角示例](../examples/diameter/)复制起点。

交付根目录七项为 `<主题>.mp4`、`bgm_mix_report.json`、`beats.json`、`contact_sheet.png`、`cover.png`、`facts_and_sources.md` 与 `src/`。`src/` 内含清单、策划方案 `src/plan.md`（不占用七件白名单，不改变内容指纹）、实现、三个 QC 报告与 `sfx_only.wav`。快审与交接分别放 `src/review/`、`src/reviews/`，临时运行放本期 `.work/`。

| 文件 | 内容 |
|---|---|
| `beats.json` | [分幕时间轴](../tools/contracts/beats.schema.json)，含光场、切镜、音效和音乐高潮点。边界用正式时间轴整数帧，阅读窗左闭右开。 |
| `facts_and_sources.md` | 上屏论断、推导、一手出处、隐喻核查与素材授权。 |
| `src/plan.md` | Architect 落盘的单期视觉世界观、逐幕演法、常量与音色方案，Render 开工直接读取。 |
| `src/manifest.json` | [单期清单](../tools/contracts/manifest.schema.json)，声明入口、两个 Composition、档案、素材、微音效和取证脚本。 |
| `src/entry.tsx` | 原生坐标的 Remotion 入口。快审与全片共用画幅，帧率及输出缩放由档案指定。 |
| `src/assets/` | 默认静态素材目录。基础字体与许可放入实际 `publicDir/fonts/`。 |
| `src/evidence/frames.py` | 指定原生代表帧，调用 `evidence_kit.main` 生成取证。 |

`entry` 相对单期 `src/`，`publicDir`、`sfx`、`evidenceScript` 相对单期目录。使用自备且获授权的配乐时，在清单填写相对仓库根的 `bgm` 和 `licenseNote`，并预先[生成节拍档案](../assets/bgm/README.md)。

## 参数与快照

- 默认档案为 [vibe-3.3](../tools/profiles/vibe-3.3.json)。单幕确需超出常规幕长时，选用 [vibe-3.4](../tools/profiles/vibe-3.4.json)，在 `overrides` 中填写 `rule: "beat_duration"`、`scope`（如 `B01`）、精确秒数 `value` 和 `reason`。例外随样片一并复核，`review` 签字时记入 `acceptedOverrides`。
- 机器路径与并发覆盖写入 `tools/env.local.json`（已被 Git 排除），字段见[配置模板](../tools/env.example.json)。FFmpeg 与 ffprobe 须同目录且均为 9.0.2，按显式路径、本机配置、`FFMPEG_BIN`、WinGet 与 PATH 顺序查找。并发按 `--concurrency`、本机配置、旧清单字段、模板默认值顺序取值。
- 运行 `python -B tools/episode.py snapshot $ep` 将 [五类原语](../core/vibe/)（`core/vibe 1.3.0`，默认对称中轴 `x=720` / 槽宽 `984px`）固定至 `src/vendor/vibe/` 并记录 SHA-256。单期入口须从 `./vendor/vibe/` 相对导入；`Fonts.tsx` 的 `extraFaces` 支持追加本地数学字体。
- `review` 签字绑定入口、两个 Composition、实际 `publicDir` 与文件集合、渲染源码、快照、SFX、BGM 本体及节拍档案、基准 `bgmGainDb`、分幕、档案与例外；改动参与绑定的文件会使样片失效。`tools/`、`evidenceScript`、`concurrency` 与 `previewFrames` 不影响签字。

## 从样片到成片

```powershell
& $python -B tools/episode.py snapshot $ep
& $python -B tools/episode.py preflight $ep --mode preview
& $python -B tools/episode.py audit $ep
& $python -B tools/episode.py preview $ep
```

| 阶段 | 命令与说明 |
|---|---|
| 预检与全幕快检 | `preflight` 核对依赖、资产与 [`check_entry.cjs`](../tools/check_entry.cjs) AST 静态 Lint；`audit` 在不渲染视频的前提下核验全片逐幕字体、阅读窗零差、非硬切接缝、居中偏移与严格 `stageAudit`（裁切、重叠、2K 读数 `< 40px`），并生成 `src/review/preview_contact_sheet.png`。 |
| 快审 | `preview` 自动先跑 `audit`（通过时复用缓存），多浏览器进程并发流式编码生成样片、混音报告、道具/尾迹/高潮静帧、手机图、全幕联系表、零外链离线审片页 `src/review/review_board.html` 及 `preview_qc.json`。 |
| 样片签字与返工 | 导演审看后登记 `review`。返工用 `handoff` 记录意见 ID、范围、保护项与证据；带开放意见可直接重跑 `audit` / `preview` 验证，再拿新证据执行 `resolve`。`full` / `ship` / `finish` / `approve` 严格拦截未关闭意见。 |
| 成片交付与复验 | `ship $ep [--work <run>] [--clean-abandoned]` 串联 `full → 响度闭环 remix → evidenceScript → finish → verify`，响度超限时在同一母版上最多自动调整两轮增益。成功后停在 `delivery`。 |

```powershell
& $python -B tools/episode.py approve $ep --gate review --note '<实际样片确认意见>'
& $python -B tools/episode.py ship $ep
& $python -B tools/episode.py verify $ep
& $python -B tools/episode.py approve $ep --gate delivery --note '<实际终审采纳意见>'
& $python -B tools/episode.py status $ep
```

## 取证、接缝与后台托管

- **接缝与阅读窗**：非硬切 `seam` 须同时满足 `seam_delta ≤ 0.01`、`max_pixel_delta ≤ 2`、`changed_pixel_ratio ≤ 0.0001`。阅读窗静态文字框按 `maxTextDelta = 0` 判绝对零差。
- **通用取证与审片页**：[`evidence_kit.py`](../tools/evidence_kit.py) 实测输出 `centering` 与 `stageAudit`，支持 `max_center_offset_px` / `--max-center-offset` 门禁。[`review_board.py`](../tools/review_board.py) 生成离线 HTML 安全区审片页，可独立调用 `python -B tools/review_board.py $ep`。
- **渲染通道**：默认 `auto` 在回环受限时切换至 `cdp-pipe`；双通道均按 `concurrency` 拉起多独立浏览器进程并发出帧，经有界队列喂入单个 FFmpeg 连续编码，不切段不落全帧 PNG，并默认启用 `--disable-gpu-rasterization` 与 `--disable-skia-graphite`。
- **后台托管**：耗时动作 `preview` / `full` / `ship` / `finish` / `verify` 支持 `--detach`，返回 `jobId`、`pid` 与日志路径，状态写入 `.work/active_job.json`，用 `job $ep --wait 30 --tail 20` 轮询进度。
- **交付复验**：`finish` 将所选档案原始字节与批准记录归档到 `src/production/<run>/`，`verify` 按归档档案只读复验分幕、媒体摘要、响度、真峰值与 D3D11VA / 软件 NV12 硬解对拍。

## 回归

```powershell
& $python -B -m unittest discover -s tools/tests -v
node --check tools/render_episode.cjs
```
