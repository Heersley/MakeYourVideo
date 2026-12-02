# 无声科普视听规范

每期使用同一份 [制作档案](../tools/profiles/) 和 [分幕](../tools/contracts/beats.schema.json)。档案的 `hard` 字段定义画幅、编码、光场、声音、运动、安全区、时长和硬解要求。

## 画面与声音

- 以中部图形推演为主。短主句、公式和读数服务于当前步骤，片名和环境光效保持克制。画面避免常驻角标、水印、免责/防御性标注（「示意 · 非按比例」「仅供参考」「教学示例」等）、进度条和底部字幕带。
- **对称视觉中轴与 `core/vibe 1.3.0`**：硬安全区 `[120, 1212]` 右侧为平台竖排按钮预留更宽边距，其中点 `666px` 比 1440px 画幅正中 `x = 720px` 左偏 `54px`。`core/vibe 1.3.0` 的 `StageBase` 默认采用对称槽 `x: 228–1212`（宽 `984px`，几何中点 `x = 720px`），`TextLifecycle` 默认无 `transform` 居中对齐，避免整体偏左；`evidence_kit` 同步输出实测居中偏移 `centering` 并支持 `--max-center-offset` 门禁。
- 用同一全局帧驱动连续舞台。同类对象通过连续形变接力，换到不同结构时让旧辅助元素先退净。相邻动作错开起势，留出阅读和思考时间。
- 摄影机只作用于动态几何层。定型的主句和标注锁定在整数像素，阅读窗内保持无损像素零差。使用[本地字体](../assets/fonts/FONT-NOTICE.md)，严禁使用系统回退字体（`Microsoft YaHei` / `SimSun` / `SimHei` / `STZhongsong`），且 Remotion `spring()` 动效须显式设置 `overshootClamping: true`；凡含数学公式、方程或数学运算符的题材，须离线加载正统 LaTeX 数学字体（`Latin Modern Math` / `LM Roman`）并配合原生 MathML（`<msub>`/`<msup>` 真上下标，禁用 `₀–₉`/`⁻¹` 等预组合上下标字符）；2K 手机可见性 L3 辅助线宽下限 `≥ 2.5px`（以上规则均由 `tools/check_entry.cjs` 在 `preflight` 阶段做 AST 静态检查）。
- 使用无旁白的独立微音效和配乐。计数、步进等动作的音效跟随同一个时间轴，混音后核对覆盖、响度、真峰值和高潮卡点。

## 审片与取证

- 渲前可先运行 `audit` 做全幕快速体检（不渲染视频）：核验全片每一幕的离线字体、阅读窗零差、非硬切接缝、居中偏移与严格 `stageAudit`（超宽裁切、兄弟重叠、2K 读数 `< 40px`），并生成带幕号标头与异常红标 `!` 的全幕 `preview_contact_sheet.png`。
- 快审（`preview`）自动复用 `audit` 缓存，交付带声视频、道具特写、文字尾迹、高潮静帧、360px 手机缩略图、全幕 `preview_contact_sheet.png` 与零外链离线安全区审片页 `review_board.html`（支持硬安全区、中轴 `x=720`、ROI、平台 UI 遮挡与 360px 手机宽度切换）。
- 全片使用多进程并发流式编码与定点无损抽样。非硬切交界要求 `seam_delta ≤ 0.01`、`max_pixel_delta ≤ 2`、变动像素占比 `≤ 0.01%`。阅读窗文字使用零差门槛。
- 正式交付核对编码、光场、运动与阅读窗、DOM 安全区和联系表、事实文件、D3D11VA 与软件解码对拍。取证和签字命令见[制作手册](PRODUCTION.md)。
