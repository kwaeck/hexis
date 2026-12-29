"""Hexis 0.4.0 acceptance tests: shared context, links, Schema 3/4, detection, review, auditors, SBOM, CLI."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
RUST_BIN = ROOT / "implementations" / "rust" / "target" / "debug" / "hexis-extract"

sys.path.insert(0, str(SRC))
from hexis import core as hx  # noqa: E402
from hexis.detect import detect_stack  # noqa: E402
from hexis.sbom import generate_sbom  # noqa: E402


def _hexis(*args: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    e = dict(os.environ if env is None else env)
    e["PYTHONPATH"] = str(SRC) + (os.pathsep + e["PYTHONPATH"] if e.get("PYTHONPATH") else "")
    return subprocess.run(
        [sys.executable, "-m", "hexis", *args],
        cwd=cwd,
        env=e,
        capture_output=True,
        text=True,
        check=False,
    )


class Hexis040Tests(unittest.TestCase):
    def test_01_shared_context_preserved_on_single_target_full_regeneration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            self.assertEqual(
                _hexis("init", "--project", str(p), "--preset", "vue3-web-app", "--target", "all").returncode,
                0,
            )
            claude_before = (p / ".claude/rules/hexis.md").read_text(encoding="utf-8")
            ctx_before = sorted(f.relative_to(p / ".hexis/context").as_posix() for f in (p / ".hexis/context").rglob("*.md"))
            self.assertGreaterEqual(len(ctx_before), 8)

            # Switch codex alone to full mode — Claude's context files MUST survive!
            r = _hexis("regenerate", "--project", str(p), "--target", "codex", "--mode", "full")
            self.assertEqual(r.returncode, 0, r.stderr)
            ctx_after = sorted(f.relative_to(p / ".hexis/context").as_posix() for f in (p / ".hexis/context").rglob("*.md"))
            self.assertEqual(ctx_before, ctx_after)
            self.assertEqual((p / ".claude/rules/hexis.md").read_text(encoding="utf-8"), claude_before)
            self.assertEqual(_hexis("check", "--project", str(p), "--target", "claude").returncode, 0)

    def test_02_missing_or_corrupt_context_manifest_fails_check_and_modified_obsolete_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            self.assertEqual(
                _hexis("init", "--project", str(p), "--preset", "fastapi-vue3-fullstack", "--target", "codex").returncode,
                0,
            )
            mf = p / ".hexis/context/.managed-files.json"
            mf.unlink()
            chk_missing = _hexis("check", "--project", str(p), "--target", "codex")
            self.assertEqual(chk_missing.returncode, 1)
            self.assertIn("missing", chk_missing.stderr)

            # Corrupt manifest with escaping path fails check
            mf.write_text('{"manifest_version": 2, "targets": {"codex": {"mode": "compact", "context_files": ["../escape.md"]}}, "files": {}}')
            chk_bad = _hexis("check", "--project", str(p), "--target", "codex")
            self.assertEqual(chk_bad.returncode, 1)

            # Regenerate repairs manifest, then modify an obsolete file locally before removing vue3
            self.assertEqual(_hexis("regenerate", "--project", str(p), "--target", "codex").returncode, 0)
            vue_lib = p / ".hexis/context/library/vue3.md"
            vue_lib.write_text("# User edited this file locally\n", encoding="utf-8")
            (p / ".hexis.json").write_text(json.dumps({
                "version": "0.4.0",
                "profiles": ["general", "python", "fastapi"],
                "library": ["python/*", "fastapi/*"],
            }))
            regen = _hexis("regenerate", "--project", str(p), "--target", "codex")
            self.assertEqual(regen.returncode, 0, regen.stderr)
            self.assertTrue(vue_lib.is_file(), "Locally modified obsolete file must be preserved")
            self.assertIn("preserved locally modified", regen.stderr)

    def test_03_all_markdown_links_resolve_in_all_three_targets_across_all_presets(self) -> None:
        ref = hx.load_reference(ROOT / "hexis.json")
        reg = hx.load_registry(ref)
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for preset in reg["manifest"]["presets"]:
            pid = preset["id"]
            with tempfile.TemporaryDirectory() as td:
                p = Path(td)
                r = _hexis("init", "--project", str(p), "--preset", pid, "--target", "all")
                self.assertEqual(r.returncode, 0, f"{pid}: {r.stderr}")
                for target_rel in ("AGENTS.md", ".claude/rules/hexis.md", ".agents/rules/hexis.md"):
                    tpath = p / target_rel
                    self.assertLessEqual(len(tpath.read_bytes()), hx.DEFAULT_COMPACT_BUDGET, f"{pid} {target_rel}")
                    for raw in link_re.findall(tpath.read_text(encoding="utf-8")):
                        if raw.startswith(("http://", "https://", "#")):
                            continue
                        resolved = (tpath.parent / raw.split("#", 1)[0]).resolve()
                        self.assertTrue(resolved.is_file(), f"{pid} {target_rel}: broken link {raw}")

    def test_04_mandatory_block_preserves_blank_line_continuations(self) -> None:
        md = "* **`[Mandatory]`** Show both states.\n\n  1. Loading\n  2. Ready\n* **`[Recommended]`** Next peer.\n"
        blocks = hx.extract_mandatory_blocks(md, "ui")
        self.assertEqual(len(blocks), 1)
        self.assertIn("1. Loading", blocks[0])
        self.assertIn("2. Ready", blocks[0])
        self.assertNotIn("Next peer", blocks[0])

    def test_05_schema_3_backward_compatibility_and_pin_enforcement(self) -> None:
        fixture = ROOT / "tests/fixtures/hexis-0.3.2.json"
        self.assertTrue(fixture.is_file())
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / ".hexis.json").write_text(json.dumps({
                "version": "0.3.2",
                "profiles": ["general", "rust"],
                "library": ["rust/*"],
            }))
            # Must fail if pinned 0.3.2 is run against 0.4.0 reference
            mismatch = _hexis("extract", "--project", str(p), "--no-user-config")
            self.assertNotEqual(mismatch.returncode, 0)
            self.assertIn("does not match", mismatch.stderr)

            # Must succeed and match Rust byte-for-byte against 0.3.2 Schema 3 fixture
            py = _hexis("extract", "--reference", str(fixture), "--project", str(p), "--no-user-config", "--mode", "compact")
            rs = subprocess.run(
                [str(RUST_BIN), "--reference", str(fixture), "--project", str(p), "--no-user-config", "--mode", "compact"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(py.returncode, 0, py.stderr)
            self.assertEqual(rs.returncode, 0, rs.stderr)
            self.assertEqual(py.stdout, rs.stdout)

    def test_06_stack_detection_clear_ambiguous_and_pnpm_lockfile(self) -> None:
        # 1. Clear FastAPI + Vue 3 fullstack
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "backend").mkdir()
            (p / "frontend").mkdir()
            (p / "backend/pyproject.toml").write_text('[project]\nname="api"\ndependencies=["fastapi>=0.115"]\n')
            (p / "frontend/package.json").write_text('{"dependencies":{"vue":"^3.5.0"}}')
            det = detect_stack(p)
            self.assertFalse(det["ambiguous"])
            self.assertEqual(det["recommended_preset"], "fastapi-vue3-fullstack")

        # 2. Ambiguous FastAPI + Django
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "a").mkdir()
            (p / "b").mkdir()
            (p / "a/requirements.txt").write_text("fastapi==0.115.6\n")
            (p / "b/requirements.txt").write_text("django==5.1.0\n")
            det = detect_stack(p)
            self.assertTrue(det["ambiguous"])
            rc = _hexis("init", "--project", str(p), "--auto").returncode
            self.assertEqual(rc, 2)
            self.assertFalse((p / ".hexis.json").exists())

        # 3. pnpm-lock.yaml alone identifies package manager, NOT vue3/react
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
            det = detect_stack(p)
            self.assertEqual(det["package_managers"], ["pnpm"])
            self.assertNotIn("vue3", det["recommended_profiles"])
            self.assertNotIn("react", det["recommended_profiles"])

    def test_07_review_auth_vs_validation_and_filename_only_status(self) -> None:
        # 1. Public FastAPI route raising HTTPException(400) is NOT labeled protected
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "app").mkdir()
            (p / ".hexis.json").write_text(json.dumps({"version": "0.4.0", "profiles": ["general", "python", "fastapi"]}))
            (p / "app/main.py").write_text(
                "from fastapi import FastAPI, HTTPException\napp = FastAPI()\n@app.get('/hello')\ndef hi(): raise HTTPException(400)\n"
            )
            (p / "app/admin.py").write_text(
                "from fastapi import APIRouter, Depends\nfrom fastapi.security import OAuth2PasswordBearer\n"
                "router = APIRouter()\n@router.get('/admin')\ndef adm(u=Depends(OAuth2PasswordBearer(tokenUrl='t'))): return u\n"
            )
            rev = _hexis("review", "--project", str(p), "--no-user-config")
            self.assertEqual(rev.returncode, 0, rev.stderr)
            self.assertIn("`app/main.py`", rev.stdout)
            self.assertIn("no in-file auth indicators", rev.stdout)
            self.assertIn("auth/access-control indicators", rev.stdout)
            self.assertIn("general.boundaries", rev.stdout)

        # 2. README-only dir reports filename_only_ok (NOT ok) and fails with --strict
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "README.md").write_text("# Hello\n")
            r = _hexis("scan", "--project", str(p), "--no-user-config", "--format", "json")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["status"], "filename_only_ok")
            r_strict = _hexis("scan", "--project", str(p), "--no-user-config", "--strict")
            self.assertEqual(r_strict.returncode, 1)

    def test_08_native_auditor_offline_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            fake_bin = p / "bin"
            fake_bin.mkdir()
            ruff = fake_bin / "ruff"
            ruff.write_text("#!/bin/sh\necho 'ruff error' >&2\nexit 2\n")
            ruff.chmod(ruff.stat().st_mode | stat.S_IEXEC)
            proj = p / "proj"
            proj.mkdir()
            (proj / ".hexis.json").write_text(json.dumps({"version": "0.4.0", "profiles": ["general", "python"]}))
            (proj / "app.py").write_text("x = 1\n")

            env = dict(os.environ, PATH=f"{fake_bin}{os.pathsep}/usr/bin:/bin")
            res = _hexis("scan", "--project", str(proj), "--no-user-config", "--run-auditors", "--format", "json", env=env)
            self.assertEqual(res.returncode, 2)
            data = json.loads(res.stdout)
            self.assertEqual(data["status"], "incomplete")
            by_tool = {a["tool"]: a["status"] for a in data["auditors"]}
            self.assertEqual(by_tool["ruff-security"], "execution_error")
            self.assertEqual(by_tool["pip-audit"], "skipped_no_project_manifest")

    def test_09_sbom_multi_ecosystem_and_strict_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pnpm-lock.yaml").write_text(
                "lockfileVersion: '9.0'\npackages:\n  '@scope/ui@1.2.3':\n    resolution: {}\n  lodash@4.17.21:\n    resolution: {}\n"
            )
            (p / "yarn.lock").write_text(
                '# yarn lockfile v1\n\n"@babel/core@^7.24.0":\n  version "7.24.5"\n\nmy-alias@npm:chalk@^5.3.0:\n  version "5.3.0"\n'
            )
            (p / "sub").mkdir()
            (p / "sub/yarn.lock").write_text(
                '__metadata:\n  version: 8\n"zod@npm:^3.23.0":\n  version: 3.23.8\n  resolution: "zod@npm:3.23.8"\n'
            )
            (p / "bun.lock").write_text(
                '// bun text lockfile\n{\n  "lockfileVersion": 0,\n  "packages": {\n    "hono": ["hono@4.6.0", {}],\n  },\n}\n'
            )
            sbom, cov = generate_sbom(p, None)
            self.assertEqual(cov["status"], "complete")
            purls = {c["purl"] for c in sbom["components"]}
            self.assertIn("pkg:npm/@scope/ui@1.2.3", purls)
            self.assertIn("pkg:npm/lodash@4.17.21", purls)
            self.assertIn("pkg:npm/@babel/core@7.24.5", purls)
            self.assertIn("pkg:npm/chalk@5.3.0", purls)
            self.assertIn("pkg:npm/zod@3.23.8", purls)
            self.assertIn("pkg:npm/hono@4.6.0", purls)

            # Adding an unreadable legacy bun.lockb makes coverage partial and fails strict CLI
            (p / "bun.lockb").write_bytes(b"\x00\x01binary-lockb")
            strict = _hexis("sbom", "--project", str(p), "--no-user-config")
            self.assertEqual(strict.returncode, 1)
            self.assertIn("coverage=partial", strict.stderr)
            best = _hexis("sbom", "--project", str(p), "--no-user-config", "--best-effort")
            self.assertEqual(best.returncode, 0)
            self.assertEqual(json.loads(best.stdout)["bomFormat"], "CycloneDX")

    def test_10_hexis_verify_and_version(self) -> None:
        v = _hexis("--version")
        self.assertEqual(v.returncode, 0)
        self.assertIn("0.4.0", v.stdout)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "src").mkdir()
            (p / "src/main.rs").write_text("fn main() {}\n")
            self.assertEqual(_hexis("init", "--project", str(p), "--preset", "rust-backend-service", "--target", "codex").returncode, 0)
            self.assertEqual(_hexis("verify", "--project", str(p), "--no-user-config", "--target", "codex").returncode, 0)
            # Bare verify defaults to saved target (codex) and mode
            self.assertEqual(_hexis("verify", "--project", str(p), "--no-user-config").returncode, 0)

    def test_11_sbom_malformed_unpinned_wildcard_and_unlocked_workspace(self) -> None:
        # Malformed pnpm-lock.yaml fails
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pnpm-lock.yaml").write_text("this: [broken\n")
            r = _hexis("sbom", "--project", str(p), "--no-user-config")
            self.assertNotEqual(r.returncode, 0)

        # Mixed requirements (>= and ==) preserves valid pin, reports partial, fails strict
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "requirements.txt").write_text("fastapi>=0.115.6\nuvicorn==0.34.0\n")
            sbom, cov = generate_sbom(p, None)
            self.assertEqual([c["name"] for c in sbom["components"]], ["uvicorn"])
            self.assertEqual(cov["status"], "partial")
            self.assertNotEqual(_hexis("sbom", "--project", str(p), "--no-user-config").returncode, 0)

        # Wildcard django==5.* must produce 0 components and fail
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "requirements.txt").write_text("django==5.*\n")
            sbom, cov = generate_sbom(p, None)
            self.assertEqual(sbom["components"], [])
            self.assertNotEqual(cov["status"], "complete")
            self.assertNotEqual(_hexis("sbom", "--project", str(p), "--no-user-config").returncode, 0)

        # Unlocked web subproject alongside locked Python subproject reports partial & fails
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "api").mkdir()
            (p / "web").mkdir()
            (p / "api/requirements.txt").write_text("fastapi==0.115.6\n")
            (p / "web/package.json").write_text('{"dependencies":{"vue":"^3.5.0"}}')
            _, cov = generate_sbom(p, None)
            self.assertEqual(cov["status"], "partial")
            self.assertNotEqual(_hexis("sbom", "--project", str(p), "--no-user-config").returncode, 0)

    def test_12_cors_not_auth_vue2_not_vue3_and_fastapi_utils_not_fastapi(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "app").mkdir()
            (p / "requirements.txt").write_text("fastapi==0.115.6\n")
            (p / "app/main.py").write_text(
                "from fastapi import FastAPI\nfrom fastapi.middleware.cors import CORSMiddleware\n"
                "app = FastAPI()\napp.add_middleware(CORSMiddleware, allow_origins=['https://example.org'])\n"
                "@app.get('/hello')\ndef hello(): return {'ok': True}\n"
            )
            self.assertEqual(_hexis("init", "--project", str(p), "--auto", "--no-user-config").returncode, 0)
            brief = _hexis("review", "--project", str(p), "--no-user-config").stdout
            line = next(s for s in brief.splitlines() if "`app/main.py`" in s)
            self.assertNotIn("protected HTTP route", line)
            self.assertIn("CORS", line)

        # Vue 2 does not select vue3; fastapi-utils does not select fastapi
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "package.json").write_text('{"dependencies":{"vue":"^2.7.16"}}')
            (p / "pyproject.toml").write_text('[project]\nname="x"\ndependencies=["fastapi-utils>=0.7"]\n')
            det = detect_stack(p)
            self.assertNotIn("vue3", det["recommended_profiles"])
            self.assertNotIn("fastapi", det["recommended_profiles"])

    def test_13_profile_change_single_target_refusal_full_mode_links_and_user_config(self) -> None:
        # 1. Single-target regenerate after profile change refuses without modifying disk
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            self.assertEqual(_hexis("init", "--project", str(p), "--preset", "vue3-web-app", "--target", "all", "--no-user-config").returncode, 0)
            (p / ".hexis.json").write_text(json.dumps({"version": "0.4.0", "profiles": ["general", "python"], "library": ["python/*"]}))
            before = {f: f.read_bytes() for f in p.rglob("*") if f.is_file()}
            r = _hexis("regenerate", "--project", str(p), "--target", "codex", "--no-user-config")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(before, {f: f.read_bytes() for f in p.rglob("*") if f.is_file()})

        # 2. Full-mode links resolve cleanly
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            self.assertEqual(_hexis("init", "--project", str(p), "--preset", "vue3-web-app", "--target", "codex", "--mode", "full", "--no-user-config").returncode, 0)
            text = (p / "AGENTS.md").read_text(encoding="utf-8")
            for raw in re.findall(r"\]\(([^)]+)\)", text):
                if not raw.startswith(("#", "http:", "https:")):
                    self.assertTrue((p / raw.split("#", 1)[0]).is_file(), raw)

        # 3. Consistent XDG user config across init, extract, review, and --no-user-config
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "proj"
            proj.mkdir()
            xdg = root / "xdg"
            (xdg / "hexis").mkdir(parents=True)
            marker = "XDG CONSISTENCY MARKER"
            (xdg / "hexis/hexis.json").write_text(json.dumps({"rules": {"general.intent": marker}}))
            env = dict(os.environ, XDG_CONFIG_HOME=str(xdg), HOME=str(root))
            self.assertEqual(_hexis("init", "--project", str(proj), "--preset", "python-fastapi-service", env=env).returncode, 0)
            self.assertIn(marker, (proj / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertIn(marker, _hexis("extract", "--project", str(proj), env=env).stdout)
            self.assertIn(marker, _hexis("review", "--project", str(proj), env=env).stdout)
            self.assertEqual(_hexis("regenerate", "--project", str(proj), "--no-user-config", env=env).returncode, 0)
            self.assertNotIn(marker, (proj / "AGENTS.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
