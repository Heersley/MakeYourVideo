import hashlib
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = [f".agents/skills/{role}-episode/SKILL.md" for role in ("produce", "render", "verify")]


class DocsTests(unittest.TestCase):
    def test_public_links_and_episode_commands(self):
        help_text = subprocess.check_output(
            [sys.executable, "-X", "utf8", "-B", "tools/episode.py", "--help"], cwd=ROOT, encoding="utf-8"
        )
        actions = set(re.search(r"\{(status,[^{}]+)\}", help_text)[1].split(","))
        docs = [
            ROOT / "README.md",
            ROOT / "AGENTS.md",
            *sorted((ROOT / "docs").glob("*.md")),
            *sorted((ROOT / ".agents/skills").glob("*/SKILL.md")),
        ]
        for doc in docs:
            rel = doc.relative_to(ROOT).as_posix()
            with self.subTest(doc=rel):
                text = doc.read_text("utf-8")
                self.assertNotRegex(text, r"阶段\s*[123一二三]|第[一二三123]阶段")
                self.assertNotRegex(text, r"四个卡点|四处人工卡点|四次批准")
                for link in re.findall(r"\[[^\]]+\]\(([^)#]+)\)", text):
                    if "://" not in link:
                        self.assertTrue((doc.parent / link).exists(), (rel, link))
                self.assertLessEqual(set(re.findall(r"tools/episode\.py ([a-z][a-z-]*)", text)), actions)
                if doc.name == "SKILL.md":
                    self.assertTrue(text.startswith("---\n"), doc)
                    header = text.split("---", 2)[1]
                    self.assertRegex(header, rf"(?m)^name:\s*{re.escape(doc.parent.name)}\s*$")
                    self.assertRegex(header, r"(?m)^description:\s*\S+")
        process = (ROOT / "docs/PROCESS.md").read_text("utf-8")
        for marker in ("review", "delivery", "两处"):
            self.assertIn(marker, process)

    def test_readme_environment_and_example(self):
        readme = (ROOT / "README.md").read_text("utf-8")
        package = json.loads((ROOT / "package.json").read_bytes())
        lock = json.loads((ROOT / "package-lock.json").read_bytes())
        self.assertIn(package["engines"]["node"], readme)
        self.assertEqual(package["devDependencies"], lock["packages"][""]["devDependencies"])
        self.assertIn("3.12.4", readme)
        self.assertIn("9.0.2", readme)
        self.assertIn("D3D11VA", readme)
        self.assertIn("jsonschema", (ROOT / "requirements.txt").read_text("utf-8"))
        self.assertTrue((ROOT / package["scripts"]["dev"].split()[-1]).is_file())

    def test_planning_references(self):
        prompt = (ROOT / "docs/prompt.md").read_text("utf-8")
        registry = json.loads((ROOT / "tools/profiles/registry.json").read_bytes())
        for name, overrides in (("vibe-3.3", []), ("vibe-3.4", ["beat_duration"])):
            with self.subTest(profile=name):
                rel = f"../tools/profiles/{name}.json"
                self.assertIn(f"]({rel})", prompt)
                raw = (ROOT / f"tools/profiles/{name}.json").read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), registry[name])
                profile = json.loads(raw)
                self.assertEqual(profile["id"], name)
                self.assertEqual(profile["allowedOverrides"], overrides)

        self.assertIn("](../assets/bgm/README.md)", prompt)
        core = ROOT / "core/vibe"
        version = json.loads((core / "version.json").read_bytes())
        self.assertTrue(version["coreVersion"])
        for filename, digest in version["files"].items():
            with self.subTest(core=filename):
                self.assertEqual(hashlib.sha256((core / filename).read_bytes()).hexdigest(), digest)

        for pattern in (r"Stage\s*[12]", r"阶段\s*[12]", r"两阶段"):
            self.assertNotRegex(prompt, pattern)
        self.assertNotRegex(prompt, r"第一件事[:：][^\n]*episode\.py")

    def test_workflow_boundaries(self):
        workflow = (ROOT / SKILLS[0]).read_text("utf-8")
        self.assertEqual(re.findall(r"approve \$ep --gate (\w+)", workflow), ["review", "delivery"])
        for skill in SKILLS[1:]:
            self.assertNotIn("approve $ep", (ROOT / skill).read_text("utf-8"))
        for name in ("AGENTS.md", "docs/PROCESS.md", "docs/prompt.md", *SKILLS):
            with self.subTest(document=name):
                doc = (ROOT / name).read_text("utf-8")
                self.assertNotRegex(doc, r"汇报(?:落盘|文件)清单|停等导演确认「策划定稿|待导演确认开渲")
        for entry in ("src/review/preview.mp4", "src/review/review_board.html", "<主题>.mp4"):
            self.assertIn(entry, workflow)
        for internal in ("prop.png", "trail.png", "climax.png", "phone.png", "preview_contact_sheet.png"):
            self.assertNotIn(internal, workflow)
