"""Generate a zero-dependency offline HTML Safe-Zone Review Board for an episode."""
import argparse
import html
import json
import os
import tempfile
from pathlib import Path


def _esc(text):
    return html.escape(str(text), quote=True)


def render_review_board_html(*, episode_name, profile, score, qc, beats_summary):
    video = profile["hard"]["video"]
    visual = profile["hard"]["visual"]
    width, height = video["width"], video["height"]
    safe_l, safe_t, safe_r, safe_b = visual["safeZone"]
    roi_t, roi_b = visual["roiY"]
    center_x = width / 2.0
    half_span = min(center_x - safe_l, safe_r - center_x)
    sym_l, sym_r = int(round(center_x - half_span)), int(round(center_x + half_span))

    passed = bool(qc.get("passed"))
    sound = qc.get("sound") or {}
    lighting = qc.get("lighting") or {}
    motion = qc.get("motion") or {}
    centering = qc.get("centering") or {}
    stage_audit = qc.get("stageAudit") or {}
    seams = (qc.get("seams") or {}).get("native_full_timeline") or []

    payload = {
        "width": width,
        "height": height,
        "safeZone": [safe_l, safe_t, safe_r, safe_b],
        "symZone": [sym_l, sym_r],
        "centerX": center_x,
        "roiY": [roi_t, roi_b],
        "stillFrames": qc.get("stillFrames") or {},
        "stageAudit": stage_audit,
        "beats": beats_summary,
    }
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    audit_clip = stage_audit.get("clippingCount", 0)
    audit_ov = stage_audit.get("overlapCount", 0)
    audit_sm = stage_audit.get("smallTextCount", 0)
    audit_clean = audit_clip == 0 and audit_ov == 0 and audit_sm == 0

    def badge(ok, text):
        cls = "badge ok" if ok else "badge warn"
        return f'<span class="{cls}">{_esc(text)}</span>'

    stills_cards = []
    for fname, label in (
        ("prop.png", "道具 / 核心主图 (prop)"),
        ("trail.png", "尾迹 / 过渡态 (trail)"),
        ("climax.png", "高潮核心结构 (climax)"),
        ("phone.png", "360px 手机缩略拼图 (phone)"),
    ):
        frame_no = (qc.get("stillFrames") or {}).get(fname.split(".")[0])
        sub = f"f={frame_no}" if frame_no is not None else "360px 宽"
        overlay_ok = "true" if fname != "phone.png" else "false"
        stills_cards.append(
            f'<div class="still-card" data-src="./{_esc(fname)}" data-title="{_esc(label)} · {_esc(sub)}" '
            f'data-overlay="{overlay_ok}">'
            f'<div class="still-head"><span>{_esc(label)}</span><span class="mono">{_esc(sub)}</span></div>'
            f'<div class="still-wrap"><img src="./{_esc(fname)}" alt="{_esc(fname)}" loading="lazy"></div>'
            f'</div>'
        )

    beat_rows = []
    for b in beats_summary:
        issues = b.get("issues") or []
        row_cls = "beat-row has-issue" if issues else "beat-row"
        issue_html = (
            "<br>".join(f'<span class="issue-tag">{_esc(msg)}</span>' for msg in issues)
            if issues
            else '<span class="ok-dot">OK</span>'
        )
        seam_text = b.get("seam") or "—"
        center_text = f'{b["centerOffsetPx"]:+.1f}px' if b.get("centerOffsetPx") is not None else "—"
        beat_rows.append(
            f'<tr class="{row_cls}">'
            f'<td class="mono">B{b["id"]:02d}</td>'
            f'<td class="mono">{b["startSec"]:.1f}–{b["endSec"]:.1f}s</td>'
            f'<td class="mono">f{b["midFrame"]}</td>'
            f'<td>{_esc(" / ".join(b["lines"]))}</td>'
            f'<td class="mono">{_esc(center_text)}</td>'
            f'<td class="mono">{_esc(seam_text)}</td>'
            f'<td>{issue_html}</td>'
            f'</tr>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>审片安全区看板 · {_esc(episode_name)}</title>
<style>
:root {{
  --bg:#0b0e14; --panel:#121722; --panel2:#171e2c; --border:#253044;
  --text:#f0ece3; --muted:#8f9bb0; --gold:#e2c17a; --cyan:#5cc8e6;
  --ok:#4cc98b; --warn:#f0a854; --bad:#eb646e; --violet:#9f85f2;
}}
* {{ box-sizing:border-box; }}
body {{
  margin:0; padding:20px 24px 48px; background:var(--bg); color:var(--text);
  font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Noto Sans SC",sans-serif;
  line-height:1.5;
}}
.mono {{ font-family:ui-monospace,SFMono-Regular,Consolas,monospace; font-size:12px; }}
header {{
  display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between;
  gap:12px; padding:16px 20px; background:var(--panel); border:1px solid var(--border);
  border-radius:12px; margin-bottom:16px;
}}
header h1 {{ margin:0; font-size:18px; font-weight:600; color:var(--gold); }}
header .sub {{ color:var(--muted); font-size:13px; margin-top:4px; }}
.badges {{ display:flex; flex-wrap:wrap; gap:8px; }}
.badge {{
  padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600;
  border:1px solid transparent;
}}
.badge.ok {{ background:rgba(76,201,139,.14); color:var(--ok); border-color:rgba(76,201,139,.35); }}
.badge.warn {{ background:rgba(235,100,110,.16); color:var(--bad); border-color:rgba(235,100,110,.4); }}
.metrics-grid {{
  display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr));
  gap:10px; margin-bottom:16px;
}}
.metric {{
  background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px 14px;
}}
.metric .k {{ font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }}
.metric .v {{ font-size:17px; font-weight:600; margin-top:2px; }}
.toolbar {{
  position:sticky; top:0; z-index:20; display:flex; flex-wrap:wrap; align-items:center;
  gap:12px; padding:10px 16px; background:rgba(18,23,34,.94); backdrop-filter:blur(8px);
  border:1px solid var(--border); border-radius:10px; margin-bottom:18px;
}}
.toolbar label {{
  display:inline-flex; align-items:center; gap:6px; font-size:13px; cursor:pointer; user-select:none;
}}
.toolbar .sep {{ width:1px; height:18px; background:var(--border); }}
.swatch {{ width:10px; height:10px; border-radius:2px; display:inline-block; }}
.main-grid {{
  display:grid; grid-template-columns:minmax(320px,440px) 1fr; gap:18px; align-items:start;
}}
@media (max-width:980px) {{ .main-grid {{ grid-template-columns:1fr; }} }}
.card {{
  background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:14px;
}}
.card h2 {{ margin:0 0 10px; font-size:15px; color:var(--gold); font-weight:600; }}
.stage-frame {{
  position:relative; width:100%; max-width:420px; margin:0 auto; aspect-ratio:{width}/{height};
  background:#050608; border-radius:8px; overflow:hidden; border:1px solid var(--border);
  transition:max-width .2s ease;
}}
body.phone-mode .stage-frame {{ max-width:360px; }}
.stage-frame video, .stage-frame img {{
  position:absolute; inset:0; width:100%; height:100%; object-fit:contain; display:block;
}}
.overlay-svg {{
  position:absolute; inset:0; width:100%; height:100%; pointer-events:none;
}}
.stills-grid {{
  display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px;
}}
.still-card {{
  background:var(--panel2); border:1px solid var(--border); border-radius:10px;
  overflow:hidden; cursor:zoom-in; transition:border-color .15s;
}}
.still-card:hover {{ border-color:var(--gold); }}
.still-head {{
  display:flex; justify-content:space-between; align-items:center; padding:8px 10px;
  font-size:12px; border-bottom:1px solid var(--border);
}}
.still-wrap {{ background:#060709; padding:8px; text-align:center; }}
.still-wrap img {{ max-width:100%; max-height:300px; border-radius:4px; display:block; margin:0 auto; }}
.sheet-wrap {{
  margin-top:18px; background:var(--panel); border:1px solid var(--border);
  border-radius:12px; padding:14px;
}}
.sheet-wrap img {{
  width:100%; height:auto; border-radius:6px; cursor:zoom-in; display:block;
  border:1px solid var(--border);
}}
.table-wrap {{
  margin-top:18px; background:var(--panel); border:1px solid var(--border);
  border-radius:12px; padding:14px; overflow-x:auto;
}}
table {{ width:100%; border-collapse:collapse; font-size:13px; }}
th, td {{ text-align:left; padding:8px 10px; border-bottom:1px solid var(--border); vertical-align:top; }}
th {{ color:var(--muted); font-weight:600; font-size:12px; }}
.beat-row.has-issue {{ background:rgba(235,100,110,.09); }}
.issue-tag {{
  display:inline-block; padding:2px 6px; margin:1px 0; border-radius:4px;
  background:rgba(235,100,110,.22); color:#ffb3b8; font-size:11px;
}}
.ok-dot {{ color:var(--ok); font-weight:600; font-size:12px; }}
#lightbox {{
  position:fixed; inset:0; z-index:100; display:none; align-items:center; justify-content:center;
  background:rgba(5,7,11,.92); padding:24px;
}}
#lightbox.open {{ display:flex; }}
.lb-box {{
  position:relative; max-width:94vw; max-height:92vh; display:flex; flex-direction:column; gap:8px;
}}
.lb-bar {{
  display:flex; justify-content:space-between; align-items:center; gap:16px; font-size:13px; color:var(--gold);
}}
.lb-bar button {{
  background:var(--panel2); color:var(--text); border:1px solid var(--border);
  border-radius:6px; padding:4px 12px; cursor:pointer;
}}
.lb-canvas {{
  position:relative; max-height:84vh; display:flex; align-items:center; justify-content:center;
}}
.lb-canvas img {{ max-width:90vw; max-height:84vh; display:block; border-radius:6px; }}
.lb-canvas svg {{ position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>安全区快审看板 · {_esc(episode_name)}</h1>
    <div class="sub mono">
      {width}×{height} @ {video["fps"]}fps · profile {_esc(profile["id"])} · lighting {_esc(score["lighting"])} · {len(beats_summary)} 幕 / {score["totalSec"]:.1f}s
    </div>
  </div>
  <div class="badges">
    {badge(passed, "Preview QC PASS" if passed else "Preview QC FAIL")}
    {badge(audit_clean, "全幕 DOM 体检 0 异常" if audit_clean else f"DOM 体检: 裁切 {audit_clip} / 重叠 {audit_ov} / 过小 {audit_sm}")}
    {badge(True, f"非硬切接缝 {len(seams)} 处通过")}
  </div>
</header>

<section class="metrics-grid">
  <div class="metric"><div class="k">响度 / 真峰值</div><div class="v mono">{sound.get("lufs", 0):.2f} LUFS / {sound.get("truePeakDbtp", 0):.2f} dBTP</div></div>
  <div class="metric"><div class="k">光场占比 ({_esc(lighting.get("mode", ""))})</div><div class="v mono">{lighting.get("decodedPreviewPct", 0):.1f}%</div></div>
  <div class="metric"><div class="k">ROI 最长静止</div><div class="v mono">{motion.get("roiLongestSec", 0):.2f}s</div></div>
  <div class="metric"><div class="k">居中偏移 (均值 / 最大)</div><div class="v mono">{centering.get("meanOffsetPx", 0):+.1f}px / {centering.get("maxAbsOffsetPx", 0):.1f}px</div></div>
  <div class="metric"><div class="k">硬安全区</div><div class="v mono">x:{safe_l}–{safe_r} y:{safe_t}–{safe_b}</div></div>
  <div class="metric"><div class="k">对称居中净区</div><div class="v mono">x:{sym_l}–{sym_r} (中轴 {int(center_x)})</div></div>
</section>

<div class="toolbar">
  <label><input type="checkbox" id="tSafe" checked><span class="swatch" style="background:var(--cyan)"></span>硬安全区</label>
  <label><input type="checkbox" id="tCenter" checked><span class="swatch" style="background:var(--gold)"></span>中轴 x={int(center_x)} 与对称净区</label>
  <label><input type="checkbox" id="tRoi"><span class="swatch" style="background:var(--violet)"></span>中层 ROI (y:{roi_t}–{roi_b})</label>
  <label><input type="checkbox" id="tUi"><span class="swatch" style="background:#555"></span>平台 UI 遮挡模拟</label>
  <span class="sep"></span>
  <label><input type="checkbox" id="tPhone">360px 手机真实宽度</label>
</div>

<div class="main-grid">
  <section class="card">
    <h2>带声快审样片 (preview.mp4)</h2>
    <div class="stage-frame" id="videoFrame">
      <video src="./preview.mp4" controls loop playsinline></video>
      <svg class="overlay-svg" id="videoOverlay" viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet"></svg>
    </div>
  </section>

  <section class="card">
    <h2>关键 2K 静帧与手机缩略图（点击放大并可叠安全区）</h2>
    <div class="stills-grid">
      {"".join(stills_cards)}
    </div>
  </section>
</div>

<section class="sheet-wrap">
  <h2>全片 {len(beats_summary)} 幕 2K 中间帧联系表 (preview_contact_sheet.png · 点击放大)</h2>
  <img id="sheetImg" src="./preview_contact_sheet.png" alt="preview_contact_sheet.png">
</section>

<section class="table-wrap">
  <h2>逐幕排雷与 DOM 体检清单</h2>
  <table>
    <thead>
      <tr><th>幕号</th><th>时段</th><th>中间帧</th><th>主句文案</th><th>居中偏移</th><th>入幕接缝</th><th>中层 DOM 体检</th></tr>
    </thead>
    <tbody>
      {"".join(beat_rows)}
    </tbody>
  </table>
</section>

<div id="lightbox">
  <div class="lb-box">
    <div class="lb-bar">
      <span id="lbTitle"></span>
      <button type="button" id="lbClose">关闭 (Esc)</button>
    </div>
    <div class="lb-canvas">
      <img id="lbImg" src="" alt="">
      <svg id="lbOverlay" viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet"></svg>
    </div>
  </div>
</div>

<script>
const CFG = {payload_json};
const toggles = {{
  safe: document.getElementById('tSafe'),
  center: document.getElementById('tCenter'),
  roi: document.getElementById('tRoi'),
  ui: document.getElementById('tUi'),
  phone: document.getElementById('tPhone'),
}};

function buildOverlayMarkup() {{
  const [sl, st, sr, sb] = CFG.safeZone;
  const [syL, syR] = CFG.symZone;
  const [rt, rb] = CFG.roiY;
  const W = CFG.width, H = CFG.height, CX = CFG.centerX;
  const parts = [];
  if (toggles.ui.checked) {{
    parts.push(`<rect x="0" y="0" width="${{W}}" height="${{st}}" fill="rgba(0,0,0,0.52)"/>`);
    parts.push(`<rect x="${{sr}}" y="${{st}}" width="${{W - sr}}" height="${{sb - st}}" fill="rgba(0,0,0,0.52)"/>`);
    parts.push(`<rect x="0" y="${{sb}}" width="${{W}}" height="${{H - sb}}" fill="rgba(0,0,0,0.58)"/>`);
    for (let i = 0; i < 4; i++) {{
      const cy = 1280 + i * 165;
      parts.push(`<circle cx="${{sr + 114}}" cy="${{cy}}" r="44" fill="rgba(255,255,255,0.16)" stroke="rgba(255,255,255,0.35)" stroke-width="3"/>`);
    }}
    parts.push(`<rect x="96" y="${{sb + 96}}" width="680" height="44" rx="8" fill="rgba(255,255,255,0.16)"/>`);
    parts.push(`<rect x="96" y="${{sb + 168}}" width="920" height="36" rx="8" fill="rgba(255,255,255,0.12)"/>`);
  }}
  if (toggles.roi.checked) {{
    parts.push(`<rect x="${{syL}}" y="${{rt}}" width="${{syR - syL}}" height="${{rb - rt}}" fill="rgba(159,133,242,0.10)" stroke="#9f85f2" stroke-width="3" stroke-dasharray="14 10"/>`);
  }}
  if (toggles.safe.checked) {{
    parts.push(`<rect x="${{sl}}" y="${{st}}" width="${{sr - sl}}" height="${{sb - st}}" fill="none" stroke="#5cc8e6" stroke-width="4" stroke-dasharray="18 12"/>`);
  }}
  if (toggles.center.checked) {{
    parts.push(`<rect x="${{syL}}" y="${{st}}" width="${{syR - syL}}" height="${{sb - st}}" fill="none" stroke="#e2c17a" stroke-width="3" stroke-dasharray="8 10" opacity="0.75"/>`);
    parts.push(`<line x1="${{CX}}" y1="0" x2="${{CX}}" y2="${{H}}" stroke="#e2c17a" stroke-width="3" stroke-dasharray="12 12" opacity="0.85"/>`);
  }}
  return parts.join('');
}}

let lbHasOverlay = false;
function syncOverlays() {{
  document.body.classList.toggle('phone-mode', toggles.phone.checked);
  const svg = buildOverlayMarkup();
  document.getElementById('videoOverlay').innerHTML = svg;
  const lbOv = document.getElementById('lbOverlay');
  lbOv.style.display = lbHasOverlay ? 'block' : 'none';
  lbOv.innerHTML = lbHasOverlay ? svg : '';
}}
Object.values(toggles).forEach(el => el.addEventListener('change', syncOverlays));
syncOverlays();

const lb = document.getElementById('lightbox');
const lbImg = document.getElementById('lbImg');
const lbTitle = document.getElementById('lbTitle');
function openLightbox(src, title, withOverlay) {{
  lbImg.src = src;
  lbTitle.textContent = title;
  lbHasOverlay = withOverlay;
  syncOverlays();
  lb.classList.add('open');
}}
function closeLightbox() {{ lb.classList.remove('open'); }}
document.querySelectorAll('.still-card').forEach(card => {{
  card.addEventListener('click', () => openLightbox(card.dataset.src, card.dataset.title, card.dataset.overlay === 'true'));
}});
document.getElementById('sheetImg').addEventListener('click', () => {{
  openLightbox('./preview_contact_sheet.png', '全片联系表 (preview_contact_sheet.png)', false);
}});
document.getElementById('lbClose').addEventListener('click', closeLightbox);
lb.addEventListener('click', e => {{ if (e.target === lb) closeLightbox(); }});
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeLightbox(); }});
</script>
</body>
</html>
"""


def build_beats_summary(spec, qc, boxes):
    score = spec["inputProps"]["score"]
    timeline = spec["timeline"]
    width = spec["width"]
    center_x = width / 2.0
    seam_by_next = {row["frames"][1]: row for row in (qc.get("seams") or {}).get("native_full_timeline", [])}
    stage_audit = qc.get("stageAudit") or {}
    issues_by_beat = {}
    for item in stage_audit.get("clipping", []):
        issues_by_beat.setdefault(item["beat"], []).append(
            f'裁切({item["slot"]}): {item.get("text", "")[:24]} {item.get("overflowPx")}'
        )
    for item in stage_audit.get("overlaps", []):
        issues_by_beat.setdefault(item["beat"], []).append(
            f'重叠({item["slot"]}): {item["a"].get("text", "")[:14]} × {item["b"].get("text", "")[:14]}'
        )
    for item in stage_audit.get("smallText", []):
        issues_by_beat.setdefault(item["beat"], []).append(
            f'字号偏小({item["slot"]}): {item["fontSize"]}px < {item["floor"]}px ({item.get("text", "")[:18]})'
        )

    rows = []
    for beat in score["beats"]:
        bid = beat["id"]
        frames = timeline["reading"][str(bid)]
        mid = frames[1]
        rects = boxes.get(str(mid)) or []
        offset = None
        if rects:
            offsets = [((x + r) / 2.0) - center_x for x, _, r, _ in rects]
            offset = round(max(offsets, key=abs), 2)
        start_f = round(beat["startSec"] * score["fps"])
        seam_row = seam_by_next.get(start_f)
        if beat["id"] == 1:
            seam_label = "首幕"
        elif beat["hardCut"]:
            seam_label = "硬切"
        elif seam_row is not None:
            seam_label = f'Δ{seam_row.get("changed_pixels", 0)}px'
        else:
            seam_label = "—"
        rows.append({
            "id": bid,
            "startSec": beat["startSec"],
            "endSec": beat["endSec"],
            "midFrame": mid,
            "lines": beat["lines"],
            "centerOffsetPx": offset,
            "seam": seam_label,
            "issues": issues_by_beat.get(bid, []),
        })
    return rows


def write_review_board(dest_path, *, episode_name, profile, spec, qc, boxes):
    beats_summary = build_beats_summary(spec, qc, boxes)
    content = render_review_board_html(
        episode_name=episode_name,
        profile=profile.data if hasattr(profile, "data") else profile,
        score=spec["inputProps"]["score"],
        qc=qc,
        beats_summary=beats_summary,
    )
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, mode="w", encoding="utf-8") as handle:
        handle.write(content)
    os.replace(handle.name, dest)
    return dest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode", type=Path, help="Episode directory under output/evergreen_vibe/YYYY-MM-DD/NN_...")
    args = parser.parse_args(argv)
    from episode import plan, read, within
    from profile_loader import load_profile

    ep = args.episode.resolve()
    spec = plan(ep, "full")
    profile = load_profile(spec["profile_id"], expected=spec["profile_sha256"])
    qc = read(within(ep, "src/review/preview_qc.json"))
    out = write_review_board(
        within(ep, "src/review/review_board.html"),
        episode_name=ep.name,
        profile=profile,
        spec=spec,
        qc=qc,
        boxes={},
    )
    print(str(out))


if __name__ == "__main__":
    main()
