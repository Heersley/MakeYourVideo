"""Collect native visual evidence from the episode's registered full Composition."""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from delivery_check import original_frames, require
from episode import ROOT, bindings, film_name, plan, read, sha256_file, within
from profile_loader import load_profile
from review_board import write_review_board


FACES = (
    ("Source Serif 4", "400", "SourceSerif4-Regular.ttf.woff2"),
    ("Source Serif 4", "600", "SourceSerif4-Semibold.ttf.woff2"),
    ("ChillJinshuSong", "400", "ChillJinshuSongRegular.woff"),
    ("ChillJinshuSong", "700", "ChillJinshuSongBold.woff"),
    ("Noto Sans SC", "400", "NotoSansSC-Regular.otf"),
    ("Noto Sans SC", "500", "NotoSansSC-Medium.otf"),
    ("JetBrains Mono", "400", "JetBrainsMono-Regular.woff2"),
    ("JetBrains Mono", "500", "JetBrainsMono-Medium.woff2"),
)


def _label_font(size=14):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def montage(frames, frame_file, output, tile_width, columns, *, labels=None, flagged=None):
    with Image.open(frame_file(frames[0])) as source:
        height = round(tile_width * source.height / source.width)
    columns = min(columns, len(frames))
    rows = (len(frames) + columns - 1) // columns
    gap = 12
    header = 24 if labels else 0
    cell_h = height + header
    sheet = Image.new("RGB", (columns * (tile_width + gap) - gap, rows * (cell_h + gap) - gap), "#131B23")
    draw = ImageDraw.Draw(sheet) if labels else None
    font = _label_font(14) if labels else None
    flagged = set(flagged or ())
    for index, frame in enumerate(frames):
        x0 = index % columns * (tile_width + gap)
        y0 = index // columns * (cell_h + gap)
        if labels:
            is_flag = frame in flagged
            bar_bg = "#7A1F2B" if is_flag else "#1B2430"
            bar_fg = "#FFD6DA" if is_flag else "#E2C17A"
            draw.rectangle([x0, y0, x0 + tile_width - 1, y0 + header - 1], fill=bar_bg)
            text = labels.get(frame, f"f{frame}")
            draw.text((x0 + 6, y0 + 4), text, fill=bar_fg, font=font)
        with Image.open(frame_file(frame)) as source:
            tile = source.convert("RGB").resize((tile_width, height), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x0, y0 + header))
    sheet.save(output)


def preview_metrics(movie, profile, count, lighting):
    video, visual = profile.hard["video"], profile.hard["visual"]
    scale, fps = video["previewScale"], video["previewFps"]
    width, height = (round(video[k] * scale) for k in ("width", "height"))
    stride = fps // visual["motionHz"]
    roi = slice(*(round(y * scale) for y in visual["roiY"]))
    cap = cv2.VideoCapture(str(movie))
    previous = None
    share = longest = run = 0
    try:
        require(abs(cap.get(cv2.CAP_PROP_FPS) - fps) < 1e-6, "快审帧率")
        for frame in range(count):
            ok, image = cap.read()
            require(ok and image.shape == (height, width, 3), f"快审画幅或帧数 {frame}")
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            share += np.mean(gray < visual["darkBelow"] if lighting == "studio_dark"
                             else gray > visual["lightAbove"])
            if frame % stride == 0:
                current = gray[roi]
                if previous is not None:
                    run = run + 1 if cv2.absdiff(current, previous).mean() < visual["roiDelta"] else 0
                    longest = max(run, longest)
                previous = current
        require(not cap.read()[0], "快审多余帧")
    finally:
        cap.release()
    return {"width": width, "height": height, "fps": fps, "frames": count,
            "lightPct": float(share * 100 / count), "roiLongestSec": longest / visual["motionHz"]}


def layout_measurements(dom, spec, profile):
    expected = {(name, weight, "loaded") for name, weight, _ in FACES}
    readings = {str(n) for frames in spec["timeline"]["reading"].values() for n in frames}
    left, top, right, bottom = profile.hard["visual"]["safeZone"]
    boxes = {}
    for frame, row in dom["frames"].items():
        loaded = {(face["family"], face["weight"], face["status"]) for face in row["faces"]}
        require(expected <= loaded, f"本地字体未完整实装 {frame}: 缺 {sorted(expected - loaded)}，实测 {sorted(loaded)}")
        require(frame not in readings or row["boxes"], f"缺少阅读窗静态文字框 {frame}")
        if frame in readings:
            for item in row["boxes"]:
                x, y, r, b = item["box"]
                require(item["opacity"] == 1 and item["stationary"] and
                        left <= x < r <= right and top <= y < b <= bottom, f"静态文字或安全区 {frame}")
        boxes[frame] = [item["box"] for item in row["boxes"]]
    public = Path(spec["publicDir"])
    fonts = [{"family": name, "weight": weight, "file": file, "status": "loaded",
              "sha256": sha256_file(within(public, Path("fonts") / file))}
             for name, weight, file in FACES]
    return boxes, fonts


def centering_metrics(boxes, readings, profile, *, max_center_offset_px=None):
    width = profile.hard["video"]["width"]
    left, _, right, _ = profile.hard["visual"]["safeZone"]
    center_x = width / 2.0
    half_span = min(center_x - left, right - center_x)
    offsets = []
    worst = None
    for frame in sorted(readings, key=int):
        for x, _, r, _ in boxes.get(frame, ()):
            offset = (x + r) / 2.0 - center_x
            offsets.append(offset)
            if worst is None or abs(offset) > abs(worst["offsetPx"]):
                worst = {"frame": int(frame), "offsetPx": round(offset, 2)}
            if max_center_offset_px is not None:
                require(abs(offset) <= max_center_offset_px,
                        f"静态文字居中偏移超限 {frame}: {offset:+.1f}px (允许 ±{max_center_offset_px}px)")
    return {
        "canvasCenterX": center_x,
        "symmetricZone": [int(round(center_x - half_span)), int(round(center_x + half_span))],
        "meanOffsetPx": round(sum(offsets) / len(offsets), 2) if offsets else 0.0,
        "maxAbsOffsetPx": round(max((abs(v) for v in offsets), default=0.0), 2),
        "worst": worst,
        "maxAllowedPx": max_center_offset_px,
    }


def stage_audit_summary(dom, spec, profile, *, strict=False, strict_readout_floor=False):
    """Audit all beat reading-window midpoint frames for clipping, text overlap, and font-size floor."""
    left, top, right, bottom = profile.hard["visual"]["safeZone"]
    check_font_floor = profile.hard["video"]["width"] >= 1000
    clipping = []
    overlaps = []
    small_text = []
    flagged_beats = set()
    flagged_frames = set()
    reading = spec["timeline"]["reading"]

    for beat_key, frames in sorted(reading.items(), key=lambda kv: int(kv[0])):
        beat_id = int(beat_key)
        mid = frames[1]
        row = dom["frames"].get(str(mid)) or {}
        audit = row.get("audit") or {}

        for item in audit.get("clipping", []):
            entry = {"beat": beat_id, "frame": mid, **item}
            clipping.append(entry)
            flagged_beats.add(beat_id)
            flagged_frames.add(mid)

        # Also check all audited items against hard safeZone even if a slot didn't set overflow:hidden
        seen_clip_boxes = {(c["slot"], tuple(c["box"])) for c in audit.get("clipping", [])}
        for item in audit.get("items", []):
            box = item["box"]
            if (item["slot"], tuple(box)) in seen_clip_boxes:
                continue
            over_l = max(0, left - box[0])
            over_t = max(0, top - box[1])
            over_r = max(0, box[2] - right)
            over_b = max(0, box[3] - bottom)
            if max(over_l, over_t, over_r, over_b) > 3:
                clipping.append({
                    "beat": beat_id, "frame": mid, "slot": item["slot"], "kind": item["kind"],
                    "text": item["text"], "box": box, "clipContainer": "safeZone",
                    "clipBox": [left, top, right, bottom],
                    "overflowPx": {"left": over_l, "top": over_t, "right": over_r, "bottom": over_b},
                })
                flagged_beats.add(beat_id)
                flagged_frames.add(mid)

        for item in audit.get("overlaps", []):
            overlaps.append({"beat": beat_id, "frame": mid, **item})
            flagged_beats.add(beat_id)
            flagged_frames.add(mid)

        if check_font_floor:
            for item in audit.get("smallText", []):
                small_text.append({"beat": beat_id, "frame": mid, **item})
                flagged_beats.add(beat_id)
                flagged_frames.add(mid)

    readout_small = [item for item in small_text if item.get("slot") == "readout"]
    layout_ok = len(clipping) == 0 and len(overlaps) == 0
    readout_ok = (not strict_readout_floor) or len(readout_small) == 0
    summary = {
        "checkedBeats": len(reading),
        "passed": layout_ok and readout_ok,
        "clippingCount": len(clipping),
        "overlapCount": len(overlaps),
        "smallTextCount": len(small_text),
        "readoutSmallCount": len(readout_small),
        "flaggedBeats": sorted(flagged_beats),
        "flaggedFrames": sorted(flagged_frames),
        "clipping": clipping,
        "overlaps": overlaps,
        "smallText": small_text,
    }
    if clipping or overlaps or small_text:
        print(
            f"[evidence] stageAudit: clipping={len(clipping)}, overlaps={len(overlaps)}, "
            f"smallText={len(small_text)}, beats={sorted(flagged_beats)}",
            file=sys.stderr,
        )
    if strict:
        details = []
        for c in clipping[:5]:
            details.append(f"B{c['beat']:02d}裁切({c['slot']}):{c.get('text','')[:20]}{c.get('overflowPx')}")
        for o in overlaps[:5]:
            details.append(f"B{o['beat']:02d}重叠({o['slot']}):{o['a'].get('text','')[:12]}x{o['b'].get('text','')[:12]}")
        if strict_readout_floor:
            for s in readout_small[:5]:
                details.append(f"B{s['beat']:02d}读数字号过小:{s['fontSize']}px<{s['floor']}px({s.get('text','')[:16]})")
        require(
            summary["passed"],
            f"全幕中层 DOM 体检发现越界/裁切或重叠: clipping={len(clipping)}, overlaps={len(overlaps)}, "
            f"readoutSmall={len(readout_small)}, beats={sorted(flagged_beats)}"
            + (" | " + "; ".join(details) if details else ""),
        )
    return summary


def _sample_lighting_pct(contact_frames, frame_file, profile, lighting):
    visual = profile.hard["visual"]
    dark = lighting == "studio_dark"
    shares = []
    for n in contact_frames:
        img = cv2.imdecode(np.fromfile(frame_file(n), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        shares.append(float(np.mean(gray < visual["darkBelow"] if dark else gray > visual["lightAbove"])))
    return round(sum(shares) * 100.0 / len(shares), 2) if shares else 0.0


def _try_reuse_audit_cache(work, current_approved, frames):
    cache_dir = work / "audit_cache"
    manifest_path = cache_dir / "audit_manifest.json"
    dom_path = cache_dir / "dom.json"
    if not (manifest_path.is_file() and dom_path.is_file()):
        return None
    try:
        meta = read(manifest_path)
    except (OSError, ValueError):
        return None
    if meta.get("approved") != current_approved:
        return None
    if not set(frames).issubset(set(meta.get("frames") or [])):
        return None
    if not all((cache_dir / f"frame-{n}.png").is_file() for n in frames):
        return None
    return cache_dir


def collect_evidence(mode, ep, work, *, cover_frame, still_frames, phone_frames=None, check=None,
                     max_center_offset_px=None, strict_stage_audit=None):
    """Run the standard pipeline. mode='audit' runs pre-render fail-fast checks without needing MP4."""
    ep, work = Path(ep).resolve(), Path(work).resolve()
    require(mode in ("audit", "preview", "full") and work.parent == within(ep, ".work"), "取证模式或 run 路径")
    audit_only = mode == "audit"
    preview = mode == "preview"
    if strict_stage_audit is None:
        strict_stage_audit = audit_only or preview
    spec = plan(ep, "full")
    profile = load_profile(spec["profile_id"], expected=spec["profile_sha256"])
    current_approved = bindings(ep, "review")
    picture_digest = media = None
    movie = None
    if not audit_only:
        picture = within(work, "picture.mp4")
        movie = within(ep, "src/review/preview.mp4") if preview else within(work, Path("delivery") / ep.name / film_name(ep))
        receipt = read(within(work, "receipt.json"))
        media = sha256_file(movie)
        picture_digest = sha256_file(picture)
        require(receipt["run"] == work.name and receipt["approved"] == current_approved
                and media == receipt["media"] and picture_digest == receipt["picture"], "本次取证来源")
        require(all(receipt.get(key) == value for key, value in profile.stamp.items()), "取证档案")
    timeline = spec["timeline"]
    contact_frames = [frames[1] for frames in timeline["reading"].values()]
    require(set(still_frames) == {"prop", "trail", "climax"}, "快审静帧名")
    if phone_frames is None:
        phone_frames = list(dict.fromkeys([*still_frames.values(), *contact_frames[:2], cover_frame]))
    frames = sorted({*timeline["frames"], *still_frames.values(), *phone_frames, cover_frame})
    require(phone_frames and all(type(n) is int and 0 <= n < spec["frames"] for n in frames), "取证帧越界")
    native = set(timeline["frames"])
    if mode == "full":
        for frame in native:
            require(receipt["frames"].get(str(frame)) == sha256_file(within(work, f"frame-{frame}.png")),
                    f"原始 PNG 摘要 {frame}")

    reused_cache = _try_reuse_audit_cache(work, current_approved, frames) if preview else None

    if audit_only:
        cache_dir = work / "audit_cache"
        shutil.rmtree(cache_dir, ignore_errors=True)
        cache_dir.mkdir(parents=True, exist_ok=True)
        config = cache_dir / "capture.json"
        config.write_text(json.dumps({"plan": spec, "frames": frames, "pngFrames": frames}), "utf-8")
        try:
            subprocess.run(["node", str(Path(__file__).with_name("collect_evidence.cjs")), str(config)],
                           cwd=ROOT, check=True, timeout=120 + 3 * len(frames))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            for name in ("chrome-launch.json", "chrome-stderr.log"):
                if (cache_dir / name).is_file():
                    shutil.copyfile(cache_dir / name, work / ("evidence-" + name))
            raise
        dom = read(cache_dir / "dom.json")
        require(set(dom["frames"]) == set(map(str, frames)), "DOM 取证帧覆盖")
        boxes, fonts = layout_measurements(dom, spec, profile)
        readings = {str(n) for frms in spec["timeline"]["reading"].values() for n in frms}
        centering = centering_metrics(boxes, readings, profile, max_center_offset_px=max_center_offset_px)
        # Measure stageAudit non-strict first so we can still save diagnostic sheet/report before raising!
        stage_audit = stage_audit_summary(dom, spec, profile, strict=False, strict_readout_floor=strict_stage_audit)
        score = spec["inputProps"]["score"]
        flagged_frames = set(stage_audit["flaggedFrames"])
        beat_labels = {
            frames_row[1]: f"B{int(beat_key):02d} f{frames_row[1]}" + (" !" if frames_row[1] in flagged_frames else "")
            for beat_key, frames_row in timeline["reading"].items()
        }
        review_dir = within(ep, "src/review")
        review_dir.mkdir(parents=True, exist_ok=True)
        montage(contact_frames, lambda n: cache_dir / f"frame-{n}.png",
                review_dir / "preview_contact_sheet.png", 240, 6,
                labels=beat_labels, flagged=flagged_frames)
        sample_light = _sample_lighting_pct(contact_frames, lambda n: cache_dir / f"frame-{n}.png", profile, score["lighting"])
        lo, hi = profile.hard["visual"]["lighting"][score["lighting"]]
        if not (lo <= sample_light <= hi):
            print(f"[evidence][warn] 全片中帧光场均值 {sample_light:.1f}% 不在 [{lo}%, {hi}%] 目标区间", file=sys.stderr)
        original = original_frames(cache_dir, score, boxes, profile, spec["applied_overrides"])
        details = check(dom["frames"], spec) if check else None
        report = {
            "mode": "audit",
            "passed": stage_audit["passed"] if strict_stage_audit else True,
            "fonts": {"families": 4, "files": 8, "faces": fonts},
            "reading": {"beats": original["reading"]},
            "seams": {"native_full_timeline": original["seams"]},
            "lightingSamplePct": sample_light,
            "centering": centering,
            "stageAudit": stage_audit,
            "contactFrames": contact_frames,
            "contactSheet": "src/review/preview_contact_sheet.png",
        }
        if details is not None:
            report["details"] = details
        (work / "audit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
        if strict_stage_audit:
            stage_audit_summary(dom, spec, profile, strict=True, strict_readout_floor=True)
        (cache_dir / "audit_manifest.json").write_text(json.dumps({
            "approved": current_approved, "frames": frames, "browser": dom["browser"],
        }), "utf-8")
        return report

    with tempfile.TemporaryDirectory(prefix="evidence-", dir=work, ignore_cleanup_errors=True) as folder:
        scratch = Path(folder)
        if reused_cache is not None:
            dom = read(reused_cache / "dom.json")
            src_dir = reused_cache
        else:
            config = scratch / "capture.json"
            config.write_text(json.dumps({"plan": spec, "frames": frames,
                                          "pngFrames": frames if preview else sorted(set(frames) - native)}), "utf-8")
            try:
                subprocess.run(["node", str(Path(__file__).with_name("collect_evidence.cjs")), str(config)],
                               cwd=ROOT, check=True, timeout=120 + 3 * len(frames))
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                for name in ("chrome-launch.json", "chrome-stderr.log"):
                    if (scratch / name).is_file():
                        shutil.copyfile(scratch / name, work / ("evidence-" + name))
                raise
            dom = read(scratch / "dom.json")
            src_dir = scratch
        require(set(dom["frames"]) == set(map(str, frames)), "DOM 取证帧覆盖")
        boxes, fonts = layout_measurements(dom, spec, profile)
        readings = {str(n) for frms in spec["timeline"]["reading"].values() for n in frms}
        centering = centering_metrics(boxes, readings, profile, max_center_offset_px=max_center_offset_px)
        stage_audit = stage_audit_summary(dom, spec, profile, strict=strict_stage_audit,
                                          strict_readout_floor=strict_stage_audit)
        score = spec["inputProps"]["score"]
        original = original_frames(src_dir if preview else work, score, boxes, profile, spec["applied_overrides"])
        details = check(dom["frames"], spec) if check else None

        def frame_file(n):
            return (work if not preview and n in native else src_dir) / f"frame-{n}.png"

        if preview:
            report = read(movie.with_name("preview_mix_report.json"))
            audio, visual = profile.hard["audio"], profile.hard["visual"]
            metrics = preview_metrics(movie, profile, plan(ep, "preview")["frames"], score["lighting"])
            low, high = visual["lighting"][score["lighting"]]
            checks = {
                "lighting": low <= metrics["lightPct"] <= high,
                "motion": metrics["roiLongestSec"] <= visual["maxStaticSec"],
                "mix": media == report["media_sha256"]
                and report["true_peak_dbtp"] <= audio["truePeakMax"]
                and report["bgm_gap_check"]["pass"] is True,
            }
            require(all(checks.values()), f"快审证据 {checks}")
            for name, frame in still_frames.items():
                shutil.copyfile(frame_file(frame), scratch / f"{name}.png")
            montage(phone_frames, frame_file, scratch / "phone.png", 360, 3)
            flagged_frames = set(stage_audit["flaggedFrames"])
            beat_labels = {
                frames_row[1]: f"B{int(beat_key):02d} f{frames_row[1]}" + (" !" if frames_row[1] in flagged_frames else "")
                for beat_key, frames_row in timeline["reading"].items()
            }
            montage(contact_frames, frame_file, scratch / "preview_contact_sheet.png", 240, 6,
                    labels=beat_labels, flagged=flagged_frames)
            copies = ["prop.png", "trail.png", "climax.png", "phone.png", "preview_contact_sheet.png"]
            report_name, dest = "preview_qc.json", movie.parent
            stop = math.ceil(metrics["frames"] * spec["fps"] / metrics["fps"])
            result = {"media_sha256": media, "passed": True, "checks": checks,
                      "media": metrics, "fonts": {"families": 4, "files": 8, "faces": fonts},
                      "reading": {"beats": original["reading"]},
                      "seams": {"preview": [row for row in original["seams"] if row["frames"][1] < stop],
                                "native_full_timeline": original["seams"]},
                      "lighting": {"mode": score["lighting"], "decodedPreviewPct": metrics["lightPct"]},
                      "motion": {"roiLongestSec": metrics["roiLongestSec"]},
                      "sound": {"lufs": report["integrated_lufs"], "truePeakDbtp": report["true_peak_dbtp"]},
                      "stillFrames": still_frames, "phoneFrames": phone_frames,
                      "contactFrames": contact_frames,
                      "centering": centering,
                      "stageAudit": stage_audit,
                      "reviewBoard": "review_board.html"}
        else:
            shutil.copyfile(frame_file(cover_frame), scratch / "cover.png")
            montage(contact_frames, frame_file, scratch / "contact_sheet.png", 240, 6)
            copies = ["cover.png", "contact_sheet.png"]
            report_name, dest = "layout.json", work
            result = {"picture_sha256": picture_digest, "media_sha256": media, "passed": True,
                      "issues": [], "boxes": boxes, "dom": {"browser": dom["browser"], "fonts": fonts},
                      "safeZone": {"rectPx": profile.hard["visual"]["safeZone"], "passed": True},
                      "centering": centering,
                      "stageAudit": stage_audit,
                      "coverFrame": cover_frame, "contactFrames": contact_frames, "nativeAudit": original}
        result["stills"] = {name: sha256_file(scratch / name) for name in copies}
        if details is not None:
            result["details"] = details
        (scratch / report_name).write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), "utf-8")
        extra_files = []
        if preview:
            write_review_board(
                scratch / "review_board.html",
                episode_name=ep.name,
                profile=profile,
                spec=spec,
                qc=result,
                boxes=boxes,
            )
            extra_files.append("review_board.html")
        for name in [*copies, *extra_files, report_name]:
            os.replace(scratch / name, dest / name)
    return result


def main(*, cover_frame=None, still_frames=None, phone_frames=None, check=None,
         max_center_offset_px=None, strict_stage_audit=None, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("audit", "preview", "full"))
    parser.add_argument("--episode", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--max-center-offset", type=float, default=max_center_offset_px)
    parser.add_argument("--strict-stage-audit", dest="strict_stage_audit", action="store_true", default=strict_stage_audit)
    parser.add_argument("--allow-stage-warnings", dest="strict_stage_audit", action="store_false")
    if cover_frame is None:
        parser.add_argument("--cover", required=True, type=int)
    if still_frames is None:
        for name in ("prop", "trail", "climax"):
            parser.add_argument("--" + name, required=True, type=int)
    args = parser.parse_args(argv)
    if still_frames is None:
        still_frames = {name: getattr(args, name) for name in ("prop", "trail", "climax")}
    collect_evidence(args.mode, args.episode, args.work, cover_frame=args.cover if cover_frame is None else cover_frame,
                     still_frames=still_frames, phone_frames=phone_frames, check=check,
                     max_center_offset_px=args.max_center_offset,
                     strict_stage_audit=args.strict_stage_audit)


if __name__ == "__main__":
    main()
