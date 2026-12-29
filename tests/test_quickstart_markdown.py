"""Run the reviewed Bash examples in QUICKSTART.md as part of verify.py."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class QuickStartMarkdown(unittest.TestCase):
    def test_published_walkthrough(self):
        text = (ROOT / "QUICKSTART.md").read_text(encoding="utf-8")
        blocks = re.findall(r"^```bash\n(.*?)^```", text, re.M | re.S)
        self.assertTrue(blocks)
        script = "\n".join(blocks)
        self.assertIn("mktemp -d", blocks[0])
        self.assertNotIn("rm -rf", script)
        self.assertNotIn("|| true", script)
        with tempfile.TemporaryDirectory(prefix="hexis docs ") as temp:
            env = dict(os.environ, TMPDIR=temp, PYTHONDONTWRITEBYTECODE="1",
                       PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
            result = subprocess.run(
                ["bash", "--norc", "-e", "-o", "pipefail", "-s"],
                cwd=ROOT, env=env, input=script, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(
                re.findall(r"^hexis-scan: (\w+) \((\d+) findings?, (\d+) active checks",
                           result.stdout, re.M),
                [("ok", "0", "8"), ("findings", "1", "8"), ("ok", "0", "8")],
            )
            self.assertIn("app/debug_client.py:2 [ERROR] (python/no-tls-verify-false", result.stdout)
            demos = list(Path(temp).glob("hexis-hello-api.*"))
            self.assertEqual(len(demos), 1)
            demo = demos[0]
            self.assertFalse((demo / "app/debug_client.py").exists())
            for name in ("app/main.py", "app/i18n.py"):
                compile((demo / name).read_text(encoding="utf-8"), name, "exec")
            for name in ("AGENTS.md", ".claude/rules/hexis.md", ".agents/rules/hexis.md"):
                body = (demo / name).read_text(encoding="utf-8")
                self.assertEqual(body.count("<!-- HEXIS:START"), 1)
                for phrase in ("Hello World i18n API Contract", "local/random-language",
                               "explicit 5s timeout", "HTTP 400"):
                    self.assertIn(phrase, body)
                self.assertNotRegex(body, "SQLAlchemy|Alembic|relational-persistence-migrations")
                refs = re.findall(r"`((?:\.\./)*\.hexis/context/[^`]+\.md)`", body)
                self.assertTrue(refs, name)
                for ref in refs:
                    self.assertTrue(((demo / name).parent / ref).resolve().is_file(), (name, ref))
            brief = (demo / "security-review.md").read_text(encoding="utf-8")
            self.assertIn("python/http-client", brief)
            self.assertIn("Hello World i18n API Contract", brief)
            self.assertIn("`app/main.py`", brief)
            self.assertIn("`app/i18n.py`", brief)
            self.assertNotIn(".hexis/context/bundles/fastapi", brief)
            self.assertNotIn(".hexis/context/library/fastapi", brief)
            sbom = json.loads((demo / "sbom.cdx.json").read_text(encoding="utf-8"))
            self.assertEqual((sbom["bomFormat"], sbom["specVersion"]), ("CycloneDX", "1.5"))
            pins = (demo / "requirements.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(pins), 2)
            self.assertCountEqual([c["purl"] for c in sbom["components"]],
                                  ["pkg:pypi/" + pin.replace("==", "@") for pin in pins])
