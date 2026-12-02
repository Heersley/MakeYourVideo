"""Tests for full-beat preview contact sheet, DOM stageAudit (clipping/overlap/font floor),
and offline HTML Safe-Zone Review Board generation.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools")]

import episode
import evidence_kit
import review_board
from _oss_env import media_tests_enabled, skip_reason


def make_2k_plan(root, entry_code, frames=60):
    (root / "public").mkdir(exist_ok=True)
    (root / "entry.tsx").write_text(entry_code, "utf-8")
    profile = episode.load_profile()
    return {
        "entry": str((root / "entry.tsx").resolve()),
        "publicDir": str((root / "public").resolve()),
        "composition": "T",
        "width": 1440,
        "height": 2560,
        "fps": 60,
        "frames": frames,
        "scale": 1,
        "concurrency": 2,
        "inputProps": {"profile": profile.data},
    }, profile


class StageAuditAndReviewBoardTests(unittest.TestCase):
    @unittest.skipUnless(media_tests_enabled(), skip_reason())
    def test_dom_stage_audit_detects_clipping_overlap_and_small_readout(self):
        workspace = ROOT / "temp/_work"
        workspace.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=workspace) as tmp:
            root = Path(tmp)
            # Frame 10: clean layout; Frame 20: nowrap clipped label + overlapping labels + 34px readout
            code = """
import {Composition, registerRoot, useCurrentFrame} from "remotion";
const Comp = () => {
  const f = useCurrentFrame();
  const broken = f >= 20;
  return (
    <div style={{position:"absolute",inset:0,width:1440,height:2560,background:"#060709"}}>
      <div data-vibe-slot="headline" style={{position:"absolute",left:228,top:240,width:984,height:480,overflow:"hidden"}}>
        <div data-vibe-static-text="true" data-holding="true"
          style={{position:"absolute",left:240,top:100,fontSize:88,color:"#f5f1e8",whiteSpace:"pre"}}>正常标题</div>
      </div>
      <div data-vibe-slot="stage" style={{position:"absolute",left:228,top:720,width:984,height:1146,overflow:"hidden"}}>
        {!broken ? (
          <>
            <div style={{position:"absolute",left:200,top:200,width:500,textAlign:"center",fontSize:52,color:"#e4dfd4",whiteSpace:"nowrap"}}>干净居中标签</div>
            <div style={{position:"absolute",left:200,top:340,width:500,textAlign:"center",fontSize:52,color:"#e2c17a",whiteSpace:"nowrap"}}>第二行无碰撞</div>
          </>
        ) : (
          <>
            <div style={{position:"absolute",left:760,top:200,width:240,fontSize:58,color:"#e4dfd4",whiteSpace:"nowrap"}}>这是一段故意超宽截断右边界的长标题(Stokes)</div>
            <div style={{position:"absolute",left:220,top:420,width:320,fontSize:52,color:"#e4dfd4",whiteSpace:"nowrap"}}>纳维方程左列</div>
            <div style={{position:"absolute",left:260,top:428,width:320,fontSize:52,color:"#e2c17a",whiteSpace:"nowrap"}}>斯托克斯重叠列</div>
          </>
        )}
      </div>
      <div data-vibe-slot="readout" style={{position:"absolute",left:228,top:1866,width:984,height:134,overflow:"hidden"}}>
        <div style={{position:"absolute",left:200,top:30,fontSize:broken ? 34 : 46,color:"#ccc6bb",whiteSpace:"nowrap"}}>
          {broken ? "Re = 4200 (过小读数)" : "Re = 4200"}
        </div>
      </div>
    </div>
  );
};
const Root = () => <Composition id="T" component={Comp} width={1440} height={2560} fps={60} durationInFrames={40}/>;
registerRoot(Root);
"""
            plan, profile = make_2k_plan(root, code, frames=40)
            work = root / "ev"
            work.mkdir()
            (work / "capture.json").write_text(json.dumps({"plan": plan, "frames": [10, 20], "pngFrames": []}), "utf-8")
            subprocess.run(["node", str(ROOT / "tools/collect_evidence.cjs"), str(work / "capture.json")],
                           cwd=ROOT, check=True, timeout=180)
            dom = json.loads((work / "dom.json").read_text("utf-8"))

            spec_clean = {"timeline": {"reading": {"1": [9, 10, 11]}}}
            clean = evidence_kit.stage_audit_summary(dom, spec_clean, profile, strict=True)
            self.assertTrue(clean["passed"], clean)
            self.assertEqual(clean["clippingCount"], 0)
            self.assertEqual(clean["overlapCount"], 0)
            self.assertEqual(clean["smallTextCount"], 0)

            spec_broken = {"timeline": {"reading": {"1": [9, 10, 11], "2": [19, 20, 21]}}}
            broken = evidence_kit.stage_audit_summary(dom, spec_broken, profile, strict=False)
            self.assertFalse(broken["passed"])
            self.assertGreaterEqual(broken["clippingCount"], 1, broken)
            self.assertGreaterEqual(broken["overlapCount"], 1, broken)
            self.assertGreaterEqual(broken["smallTextCount"], 1, broken)
            self.assertEqual(broken["flaggedBeats"], [2])
            self.assertEqual(broken["flaggedFrames"], [20])
            with self.assertRaisesRegex(ValueError, "全幕中层 DOM 体检"):
                evidence_kit.stage_audit_summary(dom, spec_broken, profile, strict=True)

    def test_labeled_montage_and_offline_review_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for f, color in ((10, (20, 30, 40)), (20, (40, 20, 30))):
                Image.new("RGB", (360, 640), color).save(root / f"frame-{f}.png")
            out_sheet = root / "preview_contact_sheet.png"
            evidence_kit.montage(
                [10, 20],
                lambda n: root / f"frame-{n}.png",
                out_sheet,
                240,
                6,
                labels={10: "B01 f10", 20: "B02 f20 !"},
                flagged={20},
            )
            with Image.open(out_sheet) as img:
                self.assertEqual(img.width, 2 * 240 + 12)
                # 24px header bar + resized 240 * 640/360 = 427px
                self.assertEqual(img.height, 427 + 24)
                # Flagged tile 2 header bar is dark crimson (#7A1F2B)
                self.assertEqual(img.getpixel((240 + 12 + 2, 2)), (0x7A, 0x1F, 0x2B))

            profile = episode.load_profile()
            score = {
                "lighting": "studio_dark",
                "fps": 60,
                "totalSec": 10.0,
                "beats": [
                    {"id": 1, "startSec": 0.0, "endSec": 5.0, "lines": ["第一幕主句"], "hardCut": False},
                    {"id": 2, "startSec": 5.0, "endSec": 10.0, "lines": ["第二幕主句"], "hardCut": False},
                ],
            }
            spec = {
                "width": 1440,
                "height": 2560,
                "timeline": {"reading": {"1": [5, 10, 15], "2": [15, 20, 25]}},
                "inputProps": {"score": score},
            }
            qc = {
                "passed": True,
                "sound": {"lufs": -15.8, "truePeakDbtp": -2.1},
                "lighting": {"mode": "studio_dark", "decodedPreviewPct": 91.2},
                "motion": {"roiLongestSec": 0.2},
                "centering": {"meanOffsetPx": 0.5, "maxAbsOffsetPx": 2.0},
                "stillFrames": {"prop": 10, "trail": 15, "climax": 20},
                "seams": {"native_full_timeline": [{"frames": [299, 300], "changed_pixels": 0}]},
                "stageAudit": {
                    "checkedBeats": 2,
                    "passed": False,
                    "clippingCount": 1,
                    "overlapCount": 0,
                    "smallTextCount": 1,
                    "flaggedBeats": [2],
                    "flaggedFrames": [20],
                    "clipping": [{"beat": 2, "frame": 20, "slot": "stage", "text": "超宽公式", "overflowPx": {"right": 18}}],
                    "overlaps": [],
                    "smallText": [{"beat": 2, "frame": 20, "slot": "readout", "text": "Re=10", "fontSize": 34, "floor": 40}],
                },
            }
            html_path = review_board.write_review_board(
                root / "review_board.html",
                episode_name="09_demo",
                profile=profile,
                spec=spec,
                qc=qc,
                boxes={"10": [[300, 320, 1140, 420]], "20": [[300, 320, 1140, 420]]},
            )
            text = html_path.read_text("utf-8")
            self.assertNotIn("https://", text)
            self.assertNotIn("http://", text)
            self.assertIn("preview_contact_sheet.png", text)
            self.assertIn("09_demo", text)
            self.assertIn("超宽公式", text)
            self.assertIn("34px", text)
            self.assertIn("x=720", text)

    def test_stage_audit_strict_blocks_small_readout_and_rework_allows_preview(self):
        # 1) Verify strict_readout_floor blocks 34px readout on 2K while allowing 46px
        profile = episode.load_profile()
        spec = {"timeline": {"reading": {"1": [9, 10, 11]}}}
        dom_bad = {"frames": {"10": {"audit": {
            "slots": {}, "items": [], "clipping": [], "overlaps": [],
            "smallText": [{"slot": "readout", "kind": "text", "text": "Re=4200", "fontSize": 34, "floor": 40, "box": [400, 1900, 600, 1940]}],
        }}}}
        with self.assertRaisesRegex(ValueError, "读数字号过小"):
            evidence_kit.stage_audit_summary(dom_bad, spec, profile, strict=True, strict_readout_floor=True)
        # Non-strict mode reports it cleanly without raising
        warn_only = evidence_kit.stage_audit_summary(dom_bad, spec, profile, strict=False, strict_readout_floor=True)
        self.assertFalse(warn_only["passed"])
        self.assertEqual(warn_only["readoutSmallCount"], 1)

        # 2) Verify open handoff allows preview/audit rework while still blocking full!
        from unittest.mock import patch
        from types import SimpleNamespace
        from test_production import score
        from test_gates import sidecar
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ep = root / "output/evergreen_vibe/2026-11-25/99_rework"
            (ep / "src/assets").mkdir(parents=True)
            (ep / "src/entry.tsx").write_text("// ok", "utf-8")
            (ep / "src/sfx.wav").write_bytes(b"RIFF")
            (root / "bed.wav").write_bytes(b"RIFF")
            sidecar(root / "bed.wav")
            (ep / "beats.json").write_text(json.dumps(score()), "utf-8")
            (ep / "src/manifest.json").write_text(json.dumps({
                "version": 1, "topic": "t.md", "entry": "entry.tsx",
                "previewComposition": "Review", "fullComposition": "Cinema",
                "previewFrames": 900, "sfx": "src/sfx.wav",
                "bgm": "bed.wav", "licenseNote": "fixture",
            }), "utf-8")
            episode.record(ep, {"kind": "handoff", "owner": "Render", "scope": "B01",
                                "protect": "all", "note": "fix font", "approved": {}, "evidence": {}})
            args = SimpleNamespace(concurrency=None, transport=None, bgm_gain=None)
            with patch.object(episode, "ROOT", root):
                # preview reaches preflight (NOT blocked by open handoff!)
                with patch.object(episode, "preflight", side_effect=RuntimeError("reached-preflight")):
                    with self.assertRaisesRegex(RuntimeError, "reached-preflight"):
                        episode.produce(ep, "preview", args)
                # full MUST remain blocked while handoff is pending (and review absent)
                with self.assertRaisesRegex(ValueError, "review|开放的导演意见"):
                    episode.produce(ep, "full", args)

    def test_preview_aborts_in_audit_before_rendering_video(self):
        """When audit fails, episode.py preview must exit before rendering picture.mp4."""
        workspace = ROOT / "temp/_work"
        workspace.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=workspace) as tmp:
            root = Path(tmp)
            ep = root / "output/evergreen_vibe/2026-11-25/98_failfast"
            src = ep / "src"
            (src / "assets").mkdir(parents=True)
            (src / "evidence").mkdir(parents=True)
            (src / "entry.tsx").write_text("// stub", "utf-8")
            (src / "sfx.wav").write_bytes(b"RIFF")
            (root / "bed.wav").write_bytes(b"RIFF")
            from test_production import score
            from test_gates import sidecar
            sidecar(root / "bed.wav")
            (ep / "beats.json").write_text(json.dumps(score()), "utf-8")
            # evidenceScript fails immediately on --mode audit (simulating clipping/overlap/seam jump)
            (src / "evidence/frames.py").write_text(
                'import sys\n'
                'mode = sys.argv[sys.argv.index("--mode") + 1]\n'
                'if mode == "audit":\n'
                '    sys.exit("AUDIT_CAUGHT_CLIPPING")\n',
                "utf-8",
            )
            (src / "manifest.json").write_text(json.dumps({
                "version": 1, "topic": "t.md", "entry": "entry.tsx",
                "previewComposition": "Review", "fullComposition": "Cinema",
                "previewFrames": 900, "sfx": "src/sfx.wav",
                "bgm": "bed.wav", "licenseNote": "fixture",
                "evidenceScript": "src/evidence/frames.py",
            }), "utf-8")
            from unittest.mock import patch
            from types import SimpleNamespace
            import argparse
            args = SimpleNamespace(action="preview", work=None, concurrency=None, transport=None, bgm_gain=None)
            with patch.object(episode, "ROOT", root), \
                 patch.object(episode, "preflight", return_value=({}, "ffmpeg")), \
                 patch.object(episode, "produce", side_effect=AssertionError("produce() must NOT run when audit fails!")):
                with self.assertRaises(subprocess.CalledProcessError):
                    episode.execute(args, ep, argparse.ArgumentParser())
            # Confirm zero picture.mp4 was created under .work/
            self.assertEqual(list((ep / ".work").rglob("picture.mp4")), [])


if __name__ == "__main__":
    unittest.main()
