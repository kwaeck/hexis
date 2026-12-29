"""Comprehensive regression and acceptance test suite for Hexis 0.3.2."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY_DIR = ROOT / "implementations" / "python"
RUST_BIN = ROOT / "implementations" / "rust" / "target" / "debug" / "hexis-extract"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PY_DIR))
import hexis_extract as hx  # noqa: E402
import pack  # noqa: E402


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


class HexisAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ref_path = ROOT / "hexis.json"
        cls.ref = hx.load_reference(cls.ref_path)
        cls.reg = hx.load_registry(cls.ref)
        cls.lib_groups = sorted({k.split("/")[0] for k in cls.ref["library"]})
        if not RUST_BIN.exists():
            proc = _run(["cargo", "build", "--manifest-path", str(ROOT / "implementations/rust/Cargo.toml")])
            assert proc.returncode == 0, proc.stderr

    def test_01_all_nine_presets_compile_fit_budget_with_wrappers_and_resolve_all_links(self) -> None:
        presets = self.reg["manifest"]["presets"]
        self.assertEqual(len(presets), 9)
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for preset in presets:
            pid = preset["id"]
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                proc = _run([
                    sys.executable, str(PY_DIR / "hexis_init.py"),
                    "--reference", str(self.ref_path), "--project", str(td_path),
                    "--preset", pid, "--target", "all",
                ])
                self.assertEqual(proc.returncode, 0, f"{pid}: {proc.stderr}")

                # Final generated agent files INCLUDING managed wrappers & frontmatter must fit <= 24 KiB
                for target_rel in ("AGENTS.md", ".claude/rules/hexis.md", ".agents/rules/hexis.md"):
                    tpath = td_path / target_rel
                    size = len(tpath.read_bytes())
                    self.assertLessEqual(size, hx.DEFAULT_COMPACT_BUDGET, f"{pid} {target_rel}: {size} bytes")

                # Recursively verify all local Markdown links across generated .hexis/context/
                ctx_dir = td_path / ".hexis/context"
                md_files = list(ctx_dir.rglob("*.md"))
                self.assertTrue(md_files, pid)
                for mf in md_files:
                    for raw_link in link_re.findall(mf.read_text(encoding="utf-8")):
                        if raw_link.startswith(("http://", "https://", "#")):
                            continue
                        clean = raw_link.split("#", 1)[0]
                        target = (mf.parent / clean).resolve()
                        self.assertTrue(target.is_file(), f"{pid}: broken link {raw_link} in {mf}")

    def test_02_python_and_rust_parity_full_and_compact(self) -> None:
        for mode in ("full", "compact"):
            for fmt in ("markdown", "json"):
                py_proc = _run([
                    sys.executable, str(PY_DIR / "hexis_extract.py"),
                    "--reference", str(self.ref_path),
                    "--project", str(ROOT / "examples/project"),
                    "--no-user-config", "--mode", mode, "--format", fmt,
                ])
                rs_proc = _run([
                    str(RUST_BIN),
                    "--reference", str(self.ref_path),
                    "--project", str(ROOT / "examples/project"),
                    "--no-user-config", "--mode", mode, "--format", fmt,
                ])
                self.assertEqual(py_proc.returncode, 0, py_proc.stderr)
                self.assertEqual(rs_proc.returncode, 0, rs_proc.stderr)
                if fmt == "json":
                    self.assertEqual(json.loads(py_proc.stdout), json.loads(rs_proc.stdout), f"{mode}/{fmt}")
                else:
                    self.assertEqual(py_proc.stdout, rs_proc.stdout, f"{mode}/{fmt}")

    def test_03_mandatory_blocks_survive_and_recommended_local_stays_recommended(self) -> None:
        doc = hx.extract(self.ref_path, ROOT / "examples/project", None)
        compact = hx.render_compact_markdown(doc)

        # Complete nested mandatory block from ui-foundations survives (all 5 states!)
        for state in ("1. **Loading**:", "2. **Empty**:", "3. **Partial / Degraded**:", "4. **Error**:", "5. **Success**:"):
            self.assertIn(state, compact)

        # Recommended project-local capability stays in Section 5, NOT Section 3
        sec3 = compact.split("### 3. Mandatory software capabilities")[1].split("### 4.")[0]
        sec5 = compact.split("### 5. Recommended software capabilities")[1].split("### 6.")[0]
        self.assertIn("rust/http-client-networking", sec3)
        self.assertIn("common/oidc-auth", sec3)
        self.assertNotIn("local/feature-flags", sec3)
        self.assertIn("local/feature-flags** (project)", sec5)

        # Tiny budget fails explicitly with actionable diagnostic
        with self.assertRaises(hx.HexisError) as ctx:
            hx.render_compact_markdown(doc, max_bytes=256)
        self.assertIn("Compact budget exceeded", str(ctx.exception))
        self.assertIn("Mandatory constraints", str(ctx.exception))

    def test_04_excluded_capability_removes_implementation_prescriptions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / ".hexis.json").write_text(
                json.dumps({
                    "version": self.ref["version"],
                    "profiles": ["general", "python", "fastapi"],
                    "library": [
                        "engineering-foundations/*",
                        "python/*",
                        "fastapi/*",
                        "!fastapi/relational-persistence-migrations",
                    ],
                }),
                encoding="utf-8",
            )
            doc = hx.extract(self.ref_path, td_path, None)
            for output in (hx.render_markdown(doc), hx.render_compact_markdown(doc)):
                self.assertNotIn("SQLAlchemy", output)
                self.assertNotIn("Alembic", output)

    def test_05_project_local_override_replaces_upstream_library(self) -> None:
        doc = hx.extract(self.ref_path, ROOT / "examples/project", None)
        entry = next(e for e in doc["library"] if e["id"] == "rust/http-client-networking")
        self.assertEqual(entry["source"], "project")
        self.assertEqual(entry["status"], "Mandatory")
        self.assertIn("rustls-tls only", entry["approved_package_or_implementation"])
        self.assertNotIn("ureq", entry["approved_package_or_implementation"])

    def test_06_safe_init_preserves_handwritten_is_idempotent_and_checks_drift(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "AGENTS.md").write_text("# My Handwritten Codex Notes\n\nKeep me.\n", encoding="utf-8")
            (td_path / ".claude/rules").mkdir(parents=True)
            (td_path / ".claude/rules/hexis.md").write_text("# Custom Claude Note\n", encoding="utf-8")
            (td_path / ".agents/rules").mkdir(parents=True)
            (td_path / ".agents/rules/hexis.md").write_text("---\ntrigger: always_on\n---\n\n# Custom AGY Note\n", encoding="utf-8")

            # Dry-run writes nothing
            dry = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--preset", "rust-backend-service", "--target", "all", "--dry-run",
            ])
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((td_path / ".hexis.json").exists())

            # Real init preserves handwritten content
            init = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--preset", "rust-backend-service", "--target", "all",
            ])
            self.assertEqual(init.returncode, 0, init.stderr)
            self.assertTrue((td_path / ".hexis/context/bundles/rust/development-guidance.md").is_file())

            agents_1 = (td_path / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# My Handwritten Codex Notes", agents_1)

            # --check passes with handwritten notes intact
            chk = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--check", "--target", "all",
            ])
            self.assertEqual(chk.returncode, 0, chk.stderr)

            # --regenerate is idempotent
            regen = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--regenerate", "--target", "all",
            ])
            self.assertEqual(regen.returncode, 0, regen.stderr)
            self.assertEqual((td_path / "AGENTS.md").read_text(encoding="utf-8"), agents_1)
            self.assertEqual(agents_1.count("<!-- HEXIS:START"), 1)

    def test_07_filesystem_conflict_leaves_zero_partial_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Pre-existing regular file named .claude blocks .claude/rules/hexis.md
            (td_path / ".claude").write_text("regular file conflict\n", encoding="utf-8")
            proc = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--preset", "rust-backend-service", "--target", "all",
            ])
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("conflicting non-directory", proc.stderr)
            # Zero partial files created
            self.assertEqual([p.name for p in td_path.iterdir()], [".claude"])

    def test_08_regenerate_cleans_obsolete_context_without_deleting_user_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            self.assertEqual(
                _run([
                    sys.executable, str(PY_DIR / "hexis_init.py"),
                    "--reference", str(self.ref_path), "--project", str(td_path),
                    "--preset", "fastapi-vue3-fullstack", "--target", "codex",
                ]).returncode,
                0,
            )
            self.assertTrue((td_path / ".hexis/context/bundles/vue3/development-guidance.md").is_file())
            self.assertTrue((td_path / ".hexis/context/library/vue3.md").is_file())
            # User adds an unrelated custom file inside .hexis/context/
            user_file = td_path / ".hexis/context/user-notes.md"
            user_file.write_text("# Keep me\n", encoding="utf-8")

            # Remove vue3 & web-ui from .hexis.json and regenerate
            (td_path / ".hexis.json").write_text(
                json.dumps({
                    "version": self.ref["version"],
                    "profiles": ["general", "python", "fastapi"],
                    "library": ["python/*", "fastapi/*"],
                }),
                encoding="utf-8",
            )
            regen = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--regenerate", "--target", "codex",
            ])
            self.assertEqual(regen.returncode, 0, regen.stderr)
            self.assertFalse((td_path / ".hexis/context/bundles/vue3/development-guidance.md").exists())
            self.assertFalse((td_path / ".hexis/context/library/vue3.md").exists())
            self.assertTrue(user_file.is_file())

    def test_09_scanner_rejects_missing_or_file_targets_and_reports_empty_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            missing = td_path / "does-not-exist"
            reg_file = td_path / "plain.txt"
            reg_file.write_text("hi\n", encoding="utf-8")
            empty_dir = td_path / "empty-proj"
            empty_dir.mkdir()

            for cmd in ("scan", "sbom"):
                p_miss = _run([
                    sys.executable, str(PY_DIR / "hexis_scan.py"), cmd,
                    "--reference", str(self.ref_path), "--project", str(missing), "--no-user-config",
                ])
                self.assertEqual(p_miss.returncode, 2, f"{cmd} missing")
                p_file = _run([
                    sys.executable, str(PY_DIR / "hexis_scan.py"), cmd,
                    "--reference", str(self.ref_path), "--project", str(reg_file), "--no-user-config",
                ])
                self.assertEqual(p_file.returncode, 2, f"{cmd} file")

            p_empty = _run([
                sys.executable, str(PY_DIR / "hexis_scan.py"), "scan",
                "--reference", str(self.ref_path), "--project", str(empty_dir),
                "--no-user-config", "--format", "json",
            ])
            self.assertEqual(p_empty.returncode, 0, p_empty.stderr)
            self.assertEqual(json.loads(p_empty.stdout)["status"], "empty_scope")

    def test_10_standalone_security_scan_with_only_packaged_reference_and_boundary_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tools_dir = td_path / "ci-tools"
            tools_dir.mkdir()
            shutil.copy2(self.ref_path, tools_dir / "hexis.json")
            shutil.copy2(PY_DIR / "hexis_extract.py", tools_dir / "hexis_extract.py")
            shutil.copy2(PY_DIR / "hexis_scan.py", tools_dir / "hexis_scan.py")

            proj = td_path / "app-repo"
            (proj / "src").mkdir(parents=True)
            (proj / ".hexis/development-guidance.d").mkdir(parents=True)
            (proj / ".hexis/context/bundles/rust").mkdir(parents=True)
            (proj / ".hexis/context/bundles/rust/development-guidance.md").write_text("# generated\n", encoding="utf-8")
            (proj / ".hexis.json").write_text(
                json.dumps({"version": self.ref["version"], "profiles": ["general", "rust", "web-ui"]}),
                encoding="utf-8",
            )
            (proj / ".hexis/development-guidance.d/10-contract.md").write_text(
                "## Local Auth Contract\n\n* **`[Mandatory]`** Validate session cookies on /api/.\n",
                encoding="utf-8",
            )
            (proj / "src/main.rs").write_text("fn main() { let _ = reqwest::Client::new(); }\n", encoding="utf-8")
            (proj / "src/view.ts").write_text("export function render(el: HTMLElement, x: string) { el.innerHTML = x; }\n", encoding="utf-8")

            proc = _run([
                sys.executable, str(tools_dir / "hexis_scan.py"), "scan",
                "--reference", str(tools_dir / "hexis.json"),
                "--project", str(proj), "--no-user-config", "--format", "json",
            ])
            self.assertEqual(proc.returncode, 1)
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], "findings")
            self.assertGreater(report["stats"]["content_inspected_files"], 0)
            self.assertGreater(report["stats"]["excluded_generated_files"], 0)
            self.assertTrue(any(f["check_id"] == "web-ui/no-raw-html-injection" for f in report["findings"]))

            brief_proc = _run([
                sys.executable, str(tools_dir / "hexis_scan.py"), "scan",
                "--reference", str(tools_dir / "hexis.json"),
                "--project", str(proj), "--no-user-config", "--format", "review-prompt", "--fail-on", "none",
            ])
            self.assertEqual(brief_proc.returncode, 0, brief_proc.stderr)
            brief = brief_proc.stdout
            self.assertIn("Local Auth Contract", brief)
            self.assertIn("`src/main.rs`", brief)
            self.assertIn("`src/view.ts`", brief)
            self.assertNotIn(".hexis/context/bundles/rust/development-guidance.md", brief)

    def test_11_empty_checks_and_invalid_check_references_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            ref_no_checks = dict(self.ref)
            ref_no_checks["checks"] = []
            ref_file = td_path / "hexis.json"
            ref_file.write_text(json.dumps(ref_no_checks), encoding="utf-8")
            proj = td_path / "proj"
            proj.mkdir()
            (proj / ".hexis.json").write_text(
                json.dumps({"version": self.ref["version"], "profiles": ["general"]}),
                encoding="utf-8",
            )
            fail_proc = _run([
                sys.executable, str(PY_DIR / "hexis_scan.py"), "scan",
                "--reference", str(ref_file), "--project", str(proj), "--no-user-config",
            ])
            self.assertEqual(fail_proc.returncode, 2)

            allow_proc = _run([
                sys.executable, str(PY_DIR / "hexis_scan.py"), "scan",
                "--reference", str(ref_file), "--project", str(proj), "--no-user-config",
                "--allow-empty-checks", "--format", "json",
            ])
            self.assertEqual(allow_proc.returncode, 0)
            self.assertEqual(json.loads(allow_proc.stdout)["status"], "no_applicable_checks")

        valid_rules = {f"{p}.{k}" for p, m in self.ref["profiles"].items() for k in m}
        valid_libs = set(self.ref["library"].keys())
        valid_profiles = set(self.ref["profiles"].keys())
        with self.assertRaises(ValueError):
            pack.validate_checks(
                [{
                    "id": "test/bad-ref",
                    "profiles": ["general"],
                    "severity": "error",
                    "kind": "regex",
                    "pattern": "foo",
                    "hexis_rule": "nonexistent.rule-key",
                    "message": "bad ref",
                }],
                valid_rules,
                valid_libs,
                valid_profiles,
            )

    def test_12_sbom_generation_cargo(self) -> None:
        proc = _run([
            sys.executable, str(PY_DIR / "hexis_scan.py"), "sbom",
            "--reference", str(self.ref_path),
            "--project", str(ROOT / "implementations/rust"),
            "--no-user-config",
        ])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sbom = json.loads(proc.stdout)
        self.assertEqual(sbom["bomFormat"], "CycloneDX")
        self.assertEqual(sbom["specVersion"], "1.5")
        self.assertTrue(any(c["purl"].startswith("pkg:cargo/serde@") for c in sbom["components"]))


if __name__ == "__main__":
    unittest.main()
