#!/usr/bin/env python3
"""Hexis developer security scanner and CycloneDX 1.5 SBOM generator (zero dependencies, Python 3.11+)."""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hexis_extract as hx  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHECKS_DIR = REPO_ROOT / "checks"

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "target",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    ".nuxt",
}

SEVERITY_RANK = {"error": 3, "warning": 2, "info": 1}
SARIF_LEVEL = {"error": "error", "warning": "warning", "info": "note"}


def _iter_project_files(project_dir: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        rel_parts = path.relative_to(project_dir).parts
        if any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        if path.is_file() and not path.is_symlink():
            files.append(path)
    return files


def _is_test_path(rel_posix: str) -> bool:
    lower = rel_posix.lower()
    parts = lower.split("/")
    name = parts[-1]
    return (
        any(p in ("tests", "test", "__tests__", "spec", "fixtures") for p in parts[:-1])
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.rs", ".test.ts", ".test.js", ".spec.ts", ".spec.js"))
    )


def _matches_any_glob(rel_posix: str, name: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(rel_posix, g) for g in globs)


def _load_checks(checks_dirs: list[Path], active_tags: set[str]) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for d in checks_dirs:
        if not d.is_dir():
            continue
        for yml in sorted(d.glob("*.yml")) + sorted(d.glob("*.yaml")):
            parsed = hx.parse_yaml(yml.read_text(encoding="utf-8"))
            for chk in (parsed.get("checks") or []):
                cid = str(chk.get("id", "")).strip()
                if not cid:
                    continue
                if chk.get("disabled"):
                    by_id.pop(cid, None)
                    continue
                by_id[cid] = chk
    active: list[dict[str, Any]] = []
    for chk in by_id.values():
        profiles = set(chk.get("profiles") or ["general"])
        if profiles & active_tags:
            active.append(chk)
    active.sort(key=lambda c: c["id"])
    return active


def _run_checks(
    project_dir: Path,
    checks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    files = _iter_project_files(project_dir)

    for path in files:
        rel_posix = path.relative_to(project_dir).as_posix()
        name = path.name
        is_test = _is_test_path(rel_posix)

        for chk in checks:
            kind = chk.get("kind", "regex")
            globs = chk.get("globs") or ["*"]
            if not _matches_any_glob(rel_posix, name, globs):
                continue
            if chk.get("skip_tests") and is_test:
                continue

            if kind == "file_forbid":
                findings.append(
                    {
                        "check_id": chk["id"],
                        "severity": chk.get("severity", "warning"),
                        "hexis_rule": chk.get("hexis_rule", ""),
                        "file": rel_posix,
                        "line": 1,
                        "message": chk.get("message", "Forbidden file present."),
                        "remediation": chk.get("remediation", ""),
                        "snippet": name,
                    }
                )
            elif kind == "regex":
                pattern = chk.get("pattern", "")
                if not pattern:
                    continue
                try:
                    raw_bytes = path.read_bytes()
                    if len(raw_bytes) > 2 * 1024 * 1024 or b"\x00" in raw_bytes[:4096]:
                        continue
                    text = raw_bytes.decode("utf-8", errors="ignore")
                except OSError:
                    continue
                rx = re.compile(pattern)
                ignore_marker = f"hexis-ignore: {chk['id']}"
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if ignore_marker in line or "hexis-ignore-all" in line:
                        continue
                    if rx.search(line):
                        findings.append(
                            {
                                "check_id": chk["id"],
                                "severity": chk.get("severity", "warning"),
                                "hexis_rule": chk.get("hexis_rule", ""),
                                "file": rel_posix,
                                "line": lineno,
                                "message": chk.get("message", "Security pattern matched."),
                                "remediation": chk.get("remediation", ""),
                                "snippet": line.strip()[:140],
                            }
                        )
            elif kind == "manifest_forbid":
                forbidden = chk.get("packages") or []
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for pkg in forbidden:
                    pkg_rx = re.compile(rf"(?m)(^|\s|\"|'){re.escape(pkg)}(\s*=|\"|'|\s|$)")
                    for lineno, line in enumerate(text.splitlines(), start=1):
                        if f"hexis-ignore: {chk['id']}" in line:
                            continue
                        if pkg_rx.search(line):
                            findings.append(
                                {
                                    "check_id": chk["id"],
                                    "severity": chk.get("severity", "error"),
                                    "hexis_rule": chk.get("hexis_rule", ""),
                                    "file": rel_posix,
                                    "line": lineno,
                                    "message": chk.get("message", f"Forbidden package {pkg!r} declared."),
                                    "remediation": chk.get("remediation", ""),
                                    "snippet": line.strip()[:140],
                                }
                            )

    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f["severity"], 0), f["file"], f["line"], f["check_id"]))
    return findings


def _run_native_auditors(project_dir: Path, active_profiles: set[str]) -> list[dict[str, Any]]:
    """Invoke installed ecosystem security tools (non-fatal if absent)."""
    results: list[dict[str, Any]] = []
    candidates: list[tuple[str, list[str], bool]] = []
    if "rust" in active_profiles and (project_dir / "Cargo.lock").is_file():
        candidates.append(("cargo-audit", ["cargo", "audit", "--quiet"], shutil.which("cargo-audit") is not None))
    if (active_profiles & {"python", "fastapi", "django"}) and shutil.which("ruff"):
        candidates.append(("ruff-security", ["ruff", "check", "--select", "S", "."], True))
    if (active_profiles & {"python", "fastapi", "django"}) and shutil.which("pip-audit"):
        candidates.append(("pip-audit", ["pip-audit"], True))
    if (active_profiles & {"web-ui", "vue3", "react"}) and (project_dir / "package-lock.json").is_file() and shutil.which("npm"):
        candidates.append(("npm-audit", ["npm", "audit", "--audit-level=moderate"], True))

    for name, cmd, available in candidates:
        if not available:
            results.append({"tool": name, "status": "skipped", "output": "not installed"})
            continue
        try:
            proc = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            results.append(
                {
                    "tool": name,
                    "status": "ok" if proc.returncode == 0 else "findings",
                    "exit_code": proc.returncode,
                    "output": combined[:4000],
                }
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            results.append({"tool": name, "status": "error", "output": str(exc)})
    return results


def _discover_boundary_files(project_dir: Path) -> list[str]:
    boundary_keywords = ("auth", "login", "session", "route", "router", "api", "handler", "middleware", "security", "db", "sql", "migration", "vault")
    found: list[str] = []
    for path in _iter_project_files(project_dir):
        rel = path.relative_to(project_dir).as_posix()
        if _is_test_path(rel):
            continue
        lower = rel.lower()
        if any(k in lower for k in boundary_keywords):
            found.append(rel)
    return found[:30]


# ---------------------------------------------------------------------------
# Formatters: text, SARIF 2.1.0, and LLM review-prompt
# ---------------------------------------------------------------------------

def _render_text(findings: list[dict[str, Any]], auditors: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    if not findings:
        lines.append("hexis-scan: no findings.")
    else:
        for f in findings:
            rule_ref = f" -> {f['hexis_rule']}" if f["hexis_rule"] else ""
            lines.append(
                f"{f['file']}:{f['line']} [{f['severity'].upper()}] ({f['check_id']}{rule_ref}) {f['message']}"
            )
            if f["remediation"]:
                lines.append(f"  fix: {f['remediation']}")
    if auditors:
        lines.append("\nEcosystem auditors:")
        for a in auditors:
            lines.append(f"  - {a['tool']}: {a['status']}")
    return "\n".join(lines) + "\n"


def _render_sarif(findings: list[dict[str, Any]], version: str) -> dict[str, Any]:
    rules_map: dict[str, dict[str, Any]] = {}
    results = []
    for f in findings:
        cid = f["check_id"]
        if cid not in rules_map:
            rules_map[cid] = {
                "id": cid,
                "shortDescription": {"text": f["message"]},
                "help": {"text": f["remediation"] or f["message"]},
                "properties": {"hexisRule": f["hexis_rule"]},
            }
        results.append(
            {
                "ruleId": cid,
                "level": SARIF_LEVEL.get(f["severity"], "warning"),
                "message": {"text": f"{f['message']} ({f['hexis_rule']})" if f["hexis_rule"] else f["message"]},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f["file"]},
                            "region": {"startLine": f["line"]},
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "hexis-scan",
                        "version": version,
                        "rules": list(rules_map.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def _render_review_prompt(
    doc: dict[str, Any],
    findings: list[dict[str, Any]],
    boundary_files: list[str],
) -> str:
    out: list[str] = [
        "# Hexis Security Review Brief\n\n",
        "Review this repository for security vulnerabilities, authorization/boundary flaws, and violations of the active Hexis policy below. ",
        "Focus on concrete, reproducible issues with file paths, line numbers, and minimal fixes.\n\n",
        f"- **Hexis version**: `{doc['version']}`\n",
        f"- **Active profiles**: {', '.join(doc['profiles'])}\n",
        f"- **Selected library entries**: {len(doc['library'])}\n\n",
        "## 1. Active Mandatory Security Constraints\n\n",
    ]
    mandatory_lines = []
    for rule in doc["rules"]:
        for line in rule["text"].splitlines():
            if "[Mandatory]" in line:
                mandatory_lines.append(f"- ({rule['key']}) {line.lstrip('*- ').strip()}")
    for entry in doc["library"]:
        if entry.get("status", "").lower() == "mandatory":
            mandatory_lines.append(
                f"- ({entry['id']}) **{entry['capability']}**: {entry['approved_package_or_implementation']}"
            )
            for r in entry.get("rules", []):
                mandatory_lines.append(f"  - {r}")
    out.extend(f"{m}\n" for m in mandatory_lines) if mandatory_lines else out.append("- (No explicit [Mandatory] rules found.)\n")

    out.append("\n## 2. Static Scan Findings\n\n")
    if not findings:
        out.append("No static pattern findings. Proceed directly to semantic review of boundary files.\n")
    else:
        for f in findings:
            out.append(
                f"- `{f['file']}:{f['line']}` **[{f['severity'].upper()}]** `{f['check_id']}` ({f['hexis_rule']}): "
                f"{f['message']} — *Fix*: {f['remediation']}\n"
            )

    out.append("\n## 3. Priority Boundary Files to Inspect\n\n")
    if boundary_files:
        for bf in boundary_files:
            out.append(f"- `{bf}`\n")
    else:
        out.append("- Inspect HTTP routes, authentication/session middleware, database queries, and subprocess calls.\n")

    return "".join(out)


# ---------------------------------------------------------------------------
# CycloneDX 1.5 SBOM generator (Cargo, Python, Node/npm)
# ---------------------------------------------------------------------------

def _purl(ecosystem: str, name: str, version: str) -> str:
    encoded_name = quote(name, safe="@/")
    encoded_ver = quote(version, safe=".-_+")
    return f"pkg:{ecosystem}/{encoded_name}@{encoded_ver}" if version else f"pkg:{ecosystem}/{encoded_name}"


def _parse_cargo_sbom(project_dir: Path) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for lock in sorted(project_dir.rglob("Cargo.lock")):
        if any(p in SKIP_DIRS for p in lock.relative_to(project_dir).parts[:-1]):
            continue
        data = tomllib.loads(lock.read_text(encoding="utf-8"))
        for pkg in data.get("package", []):
            name = pkg.get("name", "")
            ver = pkg.get("version", "")
            if name and ver and pkg.get("source"):
                components.append(
                    {
                        "type": "library",
                        "name": name,
                        "version": ver,
                        "purl": _purl("cargo", name, ver),
                        "properties": [{"name": "hexis:manifest", "value": lock.relative_to(project_dir).as_posix()}],
                    }
                )
    return components


def _parse_python_sbom(project_dir: Path) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    # 1. uv.lock (TOML)
    for lock in sorted(project_dir.rglob("uv.lock")):
        if any(p in SKIP_DIRS for p in lock.relative_to(project_dir).parts[:-1]):
            continue
        data = tomllib.loads(lock.read_text(encoding="utf-8"))
        for pkg in data.get("package", []):
            name = pkg.get("name", "")
            ver = pkg.get("version", "")
            if name and ver and pkg.get("source", {}).get("registry"):
                components.append(
                    {
                        "type": "library",
                        "name": name,
                        "version": ver,
                        "purl": _purl("pypi", name.lower(), ver),
                        "properties": [{"name": "hexis:manifest", "value": lock.relative_to(project_dir).as_posix()}],
                    }
                )
    # 2. requirements*.txt
    req_re = re.compile(r"^([A-Za-z0-9_.-]+)\s*==\s*([A-Za-z0-9_.+-]+)")
    for req in sorted(project_dir.rglob("requirements*.txt")):
        if any(p in SKIP_DIRS for p in req.relative_to(project_dir).parts[:-1]):
            continue
        for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = req_re.match(line.strip())
            if m:
                name, ver = m.group(1), m.group(2)
                components.append(
                    {
                        "type": "library",
                        "name": name,
                        "version": ver,
                        "purl": _purl("pypi", name.lower(), ver),
                        "properties": [{"name": "hexis:manifest", "value": req.relative_to(project_dir).as_posix()}],
                    }
                )
    return components


def _parse_npm_sbom(project_dir: Path) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for lock in sorted(project_dir.rglob("package-lock.json")):
        if any(p in SKIP_DIRS for p in lock.relative_to(project_dir).parts[:-1]):
            continue
        data = json.loads(lock.read_text(encoding="utf-8"))
        packages = data.get("packages") or {}
        for key, meta in packages.items():
            if not key or not isinstance(meta, dict):
                continue
            ver = meta.get("version", "")
            name = meta.get("name") or key.split("node_modules/")[-1]
            if name and ver:
                components.append(
                    {
                        "type": "library",
                        "name": name,
                        "version": ver,
                        "purl": _purl("npm", name, ver),
                        "properties": [{"name": "hexis:manifest", "value": lock.relative_to(project_dir).as_posix()}],
                    }
                )
    return components


def generate_sbom(
    project_dir: Path,
    doc: dict[str, Any] | None,
) -> dict[str, Any]:
    raw_components = (
        _parse_cargo_sbom(project_dir)
        + _parse_python_sbom(project_dir)
        + _parse_npm_sbom(project_dir)
    )
    # Deduplicate by purl in deterministic order
    seen: set[str] = set()
    components: list[dict[str, Any]] = []
    for comp in sorted(raw_components, key=lambda c: (c["purl"], c["name"], c["version"])):
        if comp["purl"] not in seen:
            seen.add(comp["purl"])
            components.append(comp)

    meta_props = []
    if doc is not None:
        meta_props.append({"name": "hexis:version", "value": doc["version"]})
        meta_props.append({"name": "hexis:profiles", "value": ",".join(doc["profiles"])})
        meta_props.append({"name": "hexis:library_count", "value": str(len(doc["library"]))})

    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": [
                {
                    "name": "hexis-scan",
                    "version": doc["version"] if doc else "0.3.0",
                }
            ],
            "component": {
                "type": "application",
                "name": project_dir.resolve().name,
                "properties": meta_props,
            },
        },
        "components": components,
    }


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hexis developer security scanner and CycloneDX 1.5 SBOM generator."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--reference", type=Path, default=REPO_ROOT / "hexis.json", help="Path to hexis.json")
    common.add_argument("--project", type=Path, default=Path("."), help="Project directory to analyze")
    common.add_argument("--no-user-config", action="store_true", help="Ignore user-level ~/.config/hexis/")
    common.add_argument("--output", type=Path, default=None, help="Write output to a file instead of stdout")

    p_scan = sub.add_parser("scan", parents=[common], help="Scan project using Hexis stack-aware security rules")
    p_scan.add_argument("--checks-dir", type=Path, default=DEFAULT_CHECKS_DIR, help="Base checks/ YAML directory")
    p_scan.add_argument(
        "--format",
        choices=("text", "json", "sarif", "review-prompt"),
        default="text",
        help="Output format (default: text)",
    )
    p_scan.add_argument(
        "--fail-on",
        choices=("error", "warning", "none"),
        default="error",
        help="Exit with code 1 if any finding meets or exceeds this severity (default: error)",
    )
    p_scan.add_argument(
        "--run-auditors",
        action="store_true",
        help="Also run installed native ecosystem auditors (cargo-audit, ruff -S, pip-audit, npm audit)",
    )

    sub.add_parser("sbom", parents=[common], help="Generate a CycloneDX 1.5 JSON SBOM from project lockfiles")

    args = parser.parse_args(argv)
    user_cfg = None if args.no_user_config else hx.default_user_config()

    try:
        doc = hx.extract(args.reference, args.project, user_cfg)
    except hx.HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "sbom":
        sbom = generate_sbom(args.project, doc)
        rendered = json.dumps(sbom, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0

    active_tags = set(doc["profiles"]) | {e["id"] for e in doc["library"]} | {
        e["id"].split("/", 1)[0] for e in doc["library"]
    }
    checks_dirs = [args.checks_dir, args.project / ".hexis" / "checks.d"]
    checks = _load_checks(checks_dirs, active_tags)
    findings = _run_checks(args.project, checks)
    auditors = _run_native_auditors(args.project, set(doc["profiles"])) if args.run_auditors else []

    if args.format == "json":
        rendered = json.dumps(
            {
                "version": doc["version"],
                "profiles": doc["profiles"],
                "findings": findings,
                "auditors": auditors,
            },
            indent=2,
            ensure_ascii=False,
        ) + "\n"
    elif args.format == "sarif":
        rendered = json.dumps(_render_sarif(findings, doc["version"]), indent=2, ensure_ascii=False) + "\n"
    elif args.format == "review-prompt":
        boundary_files = _discover_boundary_files(args.project)
        rendered = _render_review_prompt(doc, findings, boundary_files)
    else:
        rendered = _render_text(findings, auditors)

    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if args.fail_on != "none":
        threshold = SEVERITY_RANK[args.fail_on]
        if any(SEVERITY_RANK.get(f["severity"], 0) >= threshold for f in findings):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
