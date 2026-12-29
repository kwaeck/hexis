"""Comprehensive regression and acceptance test suite for Hexis 0.3.1."""
from __future__ import annotations

import json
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

    def test_01_all_nine_presets_compile_and_fit_compact_budget(self) -> None:
        presets = self.reg["manifest"]["presets"]
        self.assertEqual(len(presets), 9)
        for preset in presets:
            pid = preset["id"]
            profiles = ["general"] + [b for b in preset["bundles"] if b != "engineering-foundations"]
            resolved = hx._resolve_bundles(self.reg, profiles)
            lib_sel = [f"{p}/*" for p in resolved if p in self.lib_groups]
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                (td_path / ".hexis.json").write_text(
                    json.dumps({"version": self.ref["version"], "profiles": profiles, "library": lib_sel}),
                    encoding="utf-8",
                )
                doc = hx.extract(self.ref_path, td_path, None)
                full_md = hx.render_markdown(doc)
                compact_md = hx.render_compact_markdown(doc)
                self.assertGreater(len(full_md.encode("utf-8")), 0, pid)
                self.assertLessEqual(len(compact_md.encode("utf-8")), hx.DEFAULT_COMPACT_BUDGET, pid)
                self.assertIn("### 6. On-demand guidance index", compact_md)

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

    def test_03_mandatory_requirements_survive_and_tiny_budget_fails(self) -> None:
        doc = hx.extract(self.ref_path, ROOT / "examples/project", None)
        compact = hx.render_compact_markdown(doc)
        # Mandatory project override, mandatory library, local guidance & artifact all survive
        self.assertIn("vue3.services", compact)
        self.assertIn("rust/http-client-networking", compact)
        self.assertIn("common/oidc-auth", compact)
        self.assertIn("local/feature-flags", compact)
        self.assertIn("Local Service Boundaries", compact)
        self.assertIn("release-checklist.md", compact)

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
            full_md = hx.render_markdown(doc)
            compact_md = hx.render_compact_markdown(doc)
            for output in (full_md, compact_md):
                self.assertNotIn("SQLAlchemy", output)
                self.assertNotIn("Alembic", output)

    def test_05_project_local_override_replaces_upstream_library(self) -> None:
        doc = hx.extract(self.ref_path, ROOT / "examples/project", None)
        entry = next(e for e in doc["library"] if e["id"] == "rust/http-client-networking")
        self.assertEqual(entry["source"], "project")
        self.assertEqual(entry["status"], "Mandatory")
        self.assertIn("rustls-tls only", entry["approved_package_or_implementation"])
        self.assertNotIn("ureq", entry["approved_package_or_implementation"])

    def test_06_safe_init_preserves_handwritten_and_is_idempotent(self) -> None:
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
            self.assertTrue((td_path / ".hexis/context/bundles/rust.md").is_file())

            agents_1 = (td_path / "AGENTS.md").read_text(encoding="utf-8")
            claude_1 = (td_path / ".claude/rules/hexis.md").read_text(encoding="utf-8")
            agy_1 = (td_path / ".agents/rules/hexis.md").read_text(encoding="utf-8")
            self.assertIn("# My Handwritten Codex Notes", agents_1)
            self.assertIn("# Custom Claude Note", claude_1)
            self.assertIn("# Custom AGY Note", agy_1)

            # Second init without --force refuses to overwrite .hexis.json
            dup = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--preset", "rust-backend-service", "--target", "all",
            ])
            self.assertNotEqual(dup.returncode, 0)

            # --regenerate is idempotent and does not duplicate managed blocks
            regen = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--regenerate", "--target", "all",
            ])
            self.assertEqual(regen.returncode, 0, regen.stderr)
            self.assertEqual((td_path / "AGENTS.md").read_text(encoding="utf-8"), agents_1)
            self.assertEqual((td_path / ".claude/rules/hexis.md").read_text(encoding="utf-8"), claude_1)
            self.assertEqual((td_path / ".agents/rules/hexis.md").read_text(encoding="utf-8"), agy_1)
            self.assertEqual(agents_1.count("<!-- HEXIS:START"), 1)

    def test_07_invalid_config_leaves_existing_files_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            agents_path = td_path / "AGENTS.md"
            agents_path.write_text("# Untouched\n", encoding="utf-8")
            proc = _run([
                sys.executable, str(PY_DIR / "hexis_init.py"),
                "--reference", str(self.ref_path), "--project", str(td_path),
                "--profiles", "general,fastapi,django", "--target", "all",
            ])
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((td_path / ".hexis.json").exists())
            self.assertEqual(agents_path.read_text(encoding="utf-8"), "# Untouched\n")

    def test_08_standalone_security_scan_with_only_packaged_reference(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Copy ONLY hexis.json, hexis_extract.py, hexis_scan.py (NO checks/ dir!)
            tools_dir = td_path / "ci-tools"
            tools_dir.mkdir()
            shutil.copy2(self.ref_path, tools_dir / "hexis.json")
            shutil.copy2(PY_DIR / "hexis_extract.py", tools_dir / "hexis_extract.py")
            shutil.copy2(PY_DIR / "hexis_scan.py", tools_dir / "hexis_scan.py")

            proj = td_path / "app-repo"
            (proj / "app").mkdir(parents=True)
            (proj / ".hexis.json").write_text(
                json.dumps({"version": self.ref["version"], "profiles": ["general", "python", "fastapi"]}),
                encoding="utf-8",
            )
            (proj / "app/debug_client.py").write_text(
                'import httpx\nhttpx.get("https://example.com", verify=False)\n',
                encoding="utf-8",
            )

            proc = _run([
                sys.executable, str(tools_dir / "hexis_scan.py"), "scan",
                "--reference", str(tools_dir / "hexis.json"),
                "--project", str(proj), "--no-user-config", "--format", "json",
            ])
            self.assertEqual(proc.returncode, 1)
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], "findings")
            self.assertGreater(report["active_checks"], 0)
            self.assertGreater(report["inspected_files"], 0)
            self.assertTrue(
                any(f["check_id"] == "python/no-tls-verify-false" and f["hexis_rule"] == "python/http-client" for f in report["findings"])
            )

    def test_09_empty_checks_fails_unless_explicitly_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Strip checks from a copy of hexis.json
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
            self.assertIn("no applicable security checks", fail_proc.stderr)

            allow_proc = _run([
                sys.executable, str(PY_DIR / "hexis_scan.py"), "scan",
                "--reference", str(ref_file), "--project", str(proj), "--no-user-config",
                "--allow-empty-checks", "--format", "json",
            ])
            self.assertEqual(allow_proc.returncode, 0, allow_proc.stderr)
            self.assertEqual(json.loads(allow_proc.stdout)["status"], "no_applicable_checks")

    def test_10_invalid_check_reference_fails_validation(self) -> None:
        valid_rules = {f"{p}.{k}" for p, m in self.ref["profiles"].items() for k in m}
        valid_libs = set(self.ref["library"].keys())
        valid_profiles = set(self.ref["profiles"].keys())
        bad_check = [{
            "id": "test/bad-ref",
            "profiles": ["general"],
            "severity": "error",
            "kind": "regex",
            "pattern": "foo",
            "hexis_rule": "nonexistent.rule-key",
            "message": "bad ref",
        }]
        with self.assertRaises(ValueError):
            pack.validate_checks(bad_check, valid_rules, valid_libs, valid_profiles)

    def test_11_sbom_generation_cargo_and_python(self) -> None:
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

    def test_12_quickstart_workflow_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            demo = Path(td)
            self.assertEqual(
                _run([
                    sys.executable, str(PY_DIR / "hexis_init.py"),
                    "--reference", str(self.ref_path), "--project", str(demo),
                    "--preset", "python-fastapi-service", "--target", "all",
                ]).returncode,
                0,
            )
            (demo / ".hexis/library/local/random-language.yml").write_text(
                'id: "local/random-language"\ncapability: "Localized Greeting"\nstatus: "Mandatory"\n'
                'approved_package_or_implementation: "Internal i18n.random_language()"\n'
                'rules:\n  - "Allowlist locales only."\nverification: "Unit tests"\nexceptions: "None"\n',
                encoding="utf-8",
            )
            (demo / ".hexis/development-guidance.d/10-hello.md").write_text(
                "## Hello API\n\n* **`[Mandatory]`** Expose GET /hello.\n",
                encoding="utf-8",
            )
            self.assertEqual(
                _run([
                    sys.executable, str(PY_DIR / "hexis_init.py"),
                    "--reference", str(self.ref_path), "--project", str(demo),
                    "--regenerate", "--target", "all",
                ]).returncode,
                0,
            )
            agents = (demo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("local/random-language", agents)
            self.assertIn("Expose GET /hello", agents)
            self.assertLessEqual(len(agents.encode("utf-8")), hx.DEFAULT_COMPACT_BUDGET + 512)

            (demo / "requirements.txt").write_text("fastapi==0.115.6\nbabel==2.16.0\n", encoding="utf-8")
            sbom_proc = _run([
                sys.executable, str(PY_DIR / "hexis_scan.py"), "sbom",
                "--reference", str(self.ref_path), "--project", str(demo), "--no-user-config",
            ])
            self.assertEqual(sbom_proc.returncode, 0, sbom_proc.stderr)
            purls = [c["purl"] for c in json.loads(sbom_proc.stdout)["components"]]
            self.assertIn("pkg:pypi/fastapi@0.115.6", purls)
            self.assertIn("pkg:pypi/babel@2.16.0", purls)


if __name__ == "__main__":
    unittest.main()
