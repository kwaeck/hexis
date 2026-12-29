#!/usr/bin/env python3
"""Hexis developer security scanner and CycloneDX 1.5 SBOM generator (zero dependencies, Python 3.11+)."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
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

GENERATED_EXACT = {
    "AGENTS.md",
    ".claude/rules/hexis.md",
    ".agents/rules/hexis.md",
    "sbom.cdx.json",
    "hexis-scan.sarif",
    "security-review.md",
}

SOURCE_EXTS = {
    ".py", ".rs", ".ts", ".tsx", ".js", ".jsx", ".vue", ".go", ".java", ".kt",
    ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".sql", ".sh",
}

MANIFEST_NAMES = {
    "Cargo.toml", "Cargo.lock", "pyproject.toml", "uv.lock", "package.json",
    "package-lock.json", "pnpm-lock.yaml", "Dockerfile", "docker-compose.yml",
    "docker-compose.yaml", ".hexis.json",
}

SEVERITY_RANK = {"error": 3, "warning": 2, "info": 1}
SARIF_LEVEL = {"error": "error", "warning": "warning", "info": "note"}
VALID_SEVERITIES = set(SEVERITY_RANK.keys())
VALID_KINDS = {"regex", "file_forbid", "manifest_forbid"}

BOUNDARY_PATH_SIGNALS: list[tuple[str, str, int]] = [
    ("main", "entry point", 4),
    ("app", "application module", 3),
    ("server", "server entry point", 4),
    ("index", "entry point", 2),
    ("router", "HTTP routing", 5),
    ("route", "HTTP routing", 5),
    ("api", "API boundary", 4),
    ("endpoint", "API endpoint", 5),
    ("handler", "request handler", 4),
    ("view", "view/handler", 3),
    ("controller", "controller", 4),
    ("auth", "authentication/authorization", 6),
    ("login", "authentication", 6),
    ("session", "session handling", 5),
    ("middleware", "middleware", 5),
    ("security", "security logic", 6),
    ("db", "database access", 4),
    ("sql", "SQL/database", 4),
    ("migration", "database migration", 3),
    ("client", "external client", 4),
    ("http", "HTTP client/server", 4),
    ("config", "configuration", 3),
    ("settings", "configuration", 3),
    ("vault", "secrets/Vault", 5),
    ("kafka", "messaging", 4),
    ("consumer", "message consumer", 4),
    ("producer", "message producer", 4),
    ("service", "service layer", 3),
]

BOUNDARY_CONTENT_SIGNALS: list[tuple[re.Pattern[str], str, int]] = [
    (re.compile(r"@(app|router)\.(get|post|put|patch|delete|route)\s*\(|FastAPI\s*\(|APIRouter\s*\("), "HTTP route declaration", 7),
    (re.compile(r"\b(Router::new|axum::|actix_web|HttpServer::new|app\.(get|post|put|delete)\s*\(|urlpatterns)\b"), "HTTP route declaration", 7),
    (re.compile(r"\b(HTTPException|CORSMiddleware|Depends\s*\(|OAuth2|JWT|oidc|csrf|HttpOnly|SameSite|Authorization)\b", re.I), "auth/HTTP security boundary", 5),
    (re.compile(r"\b(httpx\.|reqwest::|fetch\s*\(|axios\.|aiohttp\.|ureq::)\b"), "external HTTP call", 5),
    (re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b.+\b(FROM|INTO|SET)\b|\bsqlx::|\brusqlite::|\bcursor\.execute\b", re.I), "database query", 5),
    (re.compile(r"\b(subprocess\.|Command::new|os\.system|eval\s*\(|exec\s*\(|pickle\.loads|yaml\.load)\b"), "OS/deserialization boundary", 5),
    (re.compile(r"\b(innerHTML|outerHTML|dangerouslySetInnerHTML|v-html|localStorage\.setItem)\b"), "DOM/browser storage sink", 5),
    (re.compile(r"\b(BaseSettings|SecretStr|SecretString|os\.environ|env::var)\b"), "config/credential handling", 4),
    (re.compile(r"\b(def |pub fn |export (default |async )?function )"), "public/module interface", 1),
]


def _validate_project_dir(project_dir: Path) -> None:
    if not project_dir.exists():
        raise hx.HexisError(f"Project directory does not exist: {project_dir}")
    if not project_dir.is_dir():
        raise hx.HexisError(f"Project path is not a directory: {project_dir}")
    try:
        next(project_dir.iterdir(), None)
    except OSError as exc:
        raise hx.HexisError(f"Project directory is not readable: {project_dir} ({exc})") from exc


def _is_generated_hexis_path(rel_posix: str) -> bool:
    return (
        rel_posix in GENERATED_EXACT
        or rel_posix.startswith(".hexis/context/")
        or rel_posix.endswith(".sarif")
    )


def _iter_project_files(project_dir: Path) -> tuple[list[Path], int]:
    """Return (files_to_scan, excluded_generated_count)."""
    files: list[Path] = []
    excluded_generated = 0
    for path in sorted(project_dir.rglob("*")):
        rel = path.relative_to(project_dir)
        rel_parts = rel.parts
        if any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        if path.is_file() and not path.is_symlink():
            rel_posix = rel.as_posix()
            if _is_generated_hexis_path(rel_posix):
                excluded_generated += 1
                continue
            files.append(path)
    return files, excluded_generated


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


def _validate_check_entry(chk: dict[str, Any], source: str) -> None:
    cid = str(chk.get("id", "")).strip()
    if not cid:
        raise hx.HexisError(f"Check missing 'id' in {source}")
    if chk.get("disabled"):
        return
    severity = str(chk.get("severity", "warning")).strip()
    if severity not in VALID_SEVERITIES:
        raise hx.HexisError(f"Invalid severity {severity!r} in check {cid!r} ({source})")
    kind = str(chk.get("kind", "regex")).strip()
    if kind not in VALID_KINDS:
        raise hx.HexisError(f"Invalid kind {kind!r} in check {cid!r} ({source})")
    if kind == "regex":
        pattern = str(chk.get("pattern", ""))
        if not pattern:
            raise hx.HexisError(f"Regex check {cid!r} missing pattern ({source})")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise hx.HexisError(f"Invalid regex in check {cid!r} ({source}): {exc}") from exc


def _load_checks(
    packaged_checks: list[dict[str, Any]],
    external_checks_dir: Path | None,
    project_checks_dir: Path,
    active_tags: set[str],
) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}

    for chk in packaged_checks:
        _validate_check_entry(chk, "hexis.json")
        by_id[str(chk["id"]).strip()] = dict(chk)

    for d in (external_checks_dir, project_checks_dir):
        if d is None:
            continue
        if d == external_checks_dir and not d.is_dir():
            raise hx.HexisError(f"External checks directory not found: {d}")
        if not d.is_dir():
            continue
        for yml in sorted(d.glob("*.yml")) + sorted(d.glob("*.yaml")):
            parsed = hx.parse_yaml(yml.read_text(encoding="utf-8"))
            for chk in (parsed.get("checks") or []):
                _validate_check_entry(chk, str(yml))
                cid = str(chk["id"]).strip()
                if chk.get("disabled"):
                    by_id.pop(cid, None)
                else:
                    by_id[cid] = dict(chk)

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
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    findings: list[dict[str, Any]] = []
    files, excluded_generated = _iter_project_files(project_dir)

    filename_checked = 0
    content_inspected = 0
    skipped_files = 0
    unreadable_files = 0

    has_file_forbid = any(c.get("kind") == "file_forbid" for c in checks)

    for path in files:
        rel_posix = path.relative_to(project_dir).as_posix()
        name = path.name
        is_test = _is_test_path(rel_posix)
        if has_file_forbid:
            filename_checked += 1

        content_checks = [
            chk for chk in checks
            if chk.get("kind", "regex") in ("regex", "manifest_forbid")
            and _matches_any_glob(rel_posix, name, chk.get("globs") or ["*"])
            and not (chk.get("skip_tests") and is_test)
        ]

        # Run filename checks
        for chk in checks:
            if chk.get("kind") == "file_forbid":
                globs = chk.get("globs") or ["*"]
                if _matches_any_glob(rel_posix, name, globs) and not (chk.get("skip_tests") and is_test):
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

        if not content_checks:
            skipped_files += 1
            continue

        try:
            raw_bytes = path.read_bytes()
        except OSError:
            unreadable_files += 1
            continue

        if len(raw_bytes) > 2 * 1024 * 1024 or b"\x00" in raw_bytes[:4096]:
            skipped_files += 1
            continue

        text = raw_bytes.decode("utf-8", errors="ignore")
        content_inspected += 1

        for chk in content_checks:
            kind = chk.get("kind", "regex")
            if kind == "regex":
                pattern = chk.get("pattern", "")
                if not pattern:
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
    stats = {
        "discovered_files": len(files),
        "filename_checked_files": filename_checked,
        "content_inspected_files": content_inspected,
        "excluded_generated_files": excluded_generated,
        "skipped_files": skipped_files,
        "unreadable_files": unreadable_files,
    }
    return findings, stats


def _run_native_auditors(project_dir: Path, active_profiles: set[str]) -> list[dict[str, Any]]:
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
            results.append({"tool": name, "status": "not_installed", "output": "tool not found on PATH"})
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
        except subprocess.TimeoutExpired:
            results.append({"tool": name, "status": "timeout", "output": "auditor timed out after 60s"})
        except OSError as exc:
            results.append({"tool": name, "status": "error", "output": str(exc)})
    return results


def _discover_review_scope(project_dir: Path, max_files: int = 20) -> dict[str, Any]:
    """Discover and rank application boundary files, excluding generated Hexis context."""
    files, excluded_generated = _iter_project_files(project_dir)
    scored_source: list[tuple[int, str, list[str]]] = []
    manifests: list[str] = []

    for path in files:
        rel = path.relative_to(project_dir).as_posix()
        if rel.startswith(".hexis/"):
            continue
        name = path.name
        if name in MANIFEST_NAMES or name.startswith("requirements"):
            manifests.append(rel)
            continue
        if path.suffix.lower() not in SOURCE_EXTS or _is_test_path(rel):
            continue

        score = 0
        reasons: list[str] = []
        lower_rel = rel.lower()
        for kw, label, weight in BOUNDARY_PATH_SIGNALS:
            if kw in lower_rel:
                score += weight
                if label not in reasons:
                    reasons.append(label)

        try:
            raw = path.read_bytes()
            if len(raw) <= 512 * 1024 and b"\x00" not in raw[:2048]:
                text = raw.decode("utf-8", errors="ignore")
                for rx, label, weight in BOUNDARY_CONTENT_SIGNALS:
                    if rx.search(text):
                        score += weight
                        if label not in reasons:
                            reasons.append(label)
        except OSError:
            reasons.append("unreadable")

        if not reasons:
            reasons.append("application source")
        scored_source.append((score, rel, reasons))

    scored_source.sort(key=lambda item: (-item[0], item[1]))

    # Small projects: include every application source file so nothing relevant is missed
    if len(scored_source) <= 15:
        included = scored_source
        omitted = 0
    else:
        included = scored_source[:max_files]
        omitted = len(scored_source) - len(included)

    return {
        "priority_files": [{"file": rel, "score": sc, "reasons": rs} for sc, rel, rs in included],
        "omitted_source_files": omitted,
        "total_source_files": len(scored_source),
        "manifests": sorted(manifests),
        "excluded_generated_files": excluded_generated,
    }


def _render_text(
    status: str,
    active_checks: int,
    stats: dict[str, int],
    findings: list[dict[str, Any]],
    auditors: list[dict[str, Any]],
) -> str:
    lines: list[str] = [
        f"hexis-scan: {status} ({len(findings)} findings, {active_checks} active checks, "
        f"{stats['content_inspected_files']} files content-inspected, "
        f"{stats['discovered_files']} discovered, {stats['skipped_files']} skipped, "
        f"{stats['excluded_generated_files']} generated excluded, {stats['unreadable_files']} unreadable)."
    ]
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
            if a["status"] in ("findings", "error", "timeout") and a.get("output"):
                lines.append(f"    {a['output'].splitlines()[0][:140]}")
    return "\n".join(lines) + "\n"


def _render_sarif(
    findings: list[dict[str, Any]],
    version: str,
    active_checks: int,
    stats: dict[str, int],
) -> dict[str, Any]:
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
                "properties": {"activeChecks": active_checks, **stats},
                "results": results,
            }
        ],
    }


def _render_review_prompt(
    doc: dict[str, Any],
    active_checks: int,
    stats: dict[str, int],
    findings: list[dict[str, Any]],
    scope: dict[str, Any],
) -> str:
    out: list[str] = [
        "# Hexis Security Review Brief\n\n",
        "Review this repository for security vulnerabilities, authorization/boundary flaws, and violations of the active Hexis policy below. ",
        "Focus on concrete, reproducible issues with file paths, line numbers, and minimal fixes.\n\n",
        f"- **Hexis version**: `{doc['version']}`\n",
        f"- **Active profiles**: {', '.join(doc['profiles'])}\n",
        f"- **Selected library entries**: {len(doc['library'])}\n",
        f"- **Static scan coverage**: {active_checks} active checks; "
        f"{stats['content_inspected_files']} content-inspected, {stats['discovered_files']} discovered, "
        f"{stats['skipped_files']} skipped, {stats['excluded_generated_files']} generated Hexis files excluded, "
        f"{stats['unreadable_files']} unreadable\n\n",
    ]

    if doc["local_guidance"]:
        out.append("## 1. Project-Specific Guidance & Contracts\n\n")
        for item in doc["local_guidance"]:
            out.append(f"<!-- local:development-guidance.d/{item['name']} -->\n{item['text']}\n\n")

    out.append("## 2. Active Mandatory Security & Engineering Constraints\n\n")
    mandatory_blocks: list[str] = []
    for rule in doc["rules"]:
        if rule["source"] in ("user", "project"):
            mandatory_blocks.append(f"- **{rule['key']}** ({rule['source']}) — {rule['text']}\n")
        elif rule["short_key"].startswith("doc-"):
            prof = rule["key"].split(".", 1)[0]
            mandatory_blocks.extend(hx._extract_mandatory_blocks(rule["text"], prof))
    for entry in doc["library"]:
        if entry.get("status", "").lower() == "mandatory":
            mandatory_blocks.append(
                f"- ({entry['id']}, {entry['source']}) **{entry['capability']}**: {entry['approved_package_or_implementation']}\n"
            )
            for r in entry.get("rules", []):
                mandatory_blocks.append(f"  - {r}\n")
    if mandatory_blocks:
        out.extend(mandatory_blocks)
    else:
        out.append("- (No explicit [Mandatory] rules found.)\n")

    out.append("\n## 3. Static Scan Findings\n\n")
    if not findings:
        out.append("No static pattern findings. Proceed directly to semantic review of the application files below.\n")
    else:
        for f in findings:
            out.append(
                f"- `{f['file']}:{f['line']}` **[{f['severity'].upper()}]** `{f['check_id']}` ({f['hexis_rule']}): "
                f"{f['message']} — *Fix*: {f['remediation']}\n"
            )

    out.append("\n## 4. Application Files to Inspect\n\n")
    if scope["priority_files"]:
        for item in scope["priority_files"]:
            reasons = ", ".join(item["reasons"])
            out.append(f"- `{item['file']}` ({reasons})\n")
        if scope["omitted_source_files"]:
            out.append(
                f"\n*Note*: {scope['omitted_source_files']} additional application source files were omitted due to the review list limit.\n"
            )
    else:
        out.append("- No application source files were discovered in this directory.\n")

    if scope["manifests"]:
        out.append("\n### Dependency Manifests & Configuration\n\n")
        for mf in scope["manifests"]:
            out.append(f"- `{mf}`\n")

    out.append(
        "\n## 5. Review Scope & Limitations\n\n"
        "- Generated Hexis context and agent instruction files were excluded from application review targets.\n"
        "- Static checks cover known syntax sinks and secret patterns only; they do not verify runtime authorization, business logic, or transitive CVE exposure (run `hexis_scan.py sbom` with an external vulnerability scanner for CVEs).\n"
    )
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


def generate_sbom(project_dir: Path, doc: dict[str, Any] | None) -> dict[str, Any]:
    raw_components = (
        _parse_cargo_sbom(project_dir)
        + _parse_python_sbom(project_dir)
        + _parse_npm_sbom(project_dir)
    )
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
            "tools": [{"name": "hexis-scan", "version": doc["version"] if doc else "0.3.2"}],
            "component": {
                "type": "application",
                "name": project_dir.resolve().name,
                "properties": meta_props,
            },
        },
        "components": components,
    }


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
    p_scan.add_argument(
        "--checks-dir",
        type=Path,
        default=None,
        help="Optional external checks/ directory to overlay on top of packaged hexis.json checks",
    )
    p_scan.add_argument(
        "--allow-empty-checks",
        action="store_true",
        help="Do not treat zero active checks as a configuration error",
    )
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
        _validate_project_dir(args.project)
        ref = hx.load_reference(args.reference)
        doc = hx.extract(args.reference, args.project, user_cfg)
    except (hx.HexisError, OSError, json.JSONDecodeError) as exc:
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
    try:
        checks = _load_checks(
            list(ref.get("checks") or []),
            args.checks_dir,
            args.project / ".hexis" / "checks.d",
            active_tags,
        )
    except (hx.HexisError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not checks and not args.allow_empty_checks:
        print(
            "error: no applicable security checks loaded (0 active checks). "
            "Verify hexis.json contains packaged checks or pass --allow-empty-checks explicitly.",
            file=sys.stderr,
        )
        return 2

    findings, stats = _run_checks(args.project, checks)
    auditors = _run_native_auditors(args.project, set(doc["profiles"])) if args.run_auditors else []
    auditor_failed = any(a.get("status") in ("findings", "error", "timeout") for a in auditors)

    if not checks:
        status = "no_applicable_checks"
    elif stats["unreadable_files"] > 0:
        status = "incomplete"
    elif stats["discovered_files"] == 0:
        status = "empty_scope"
    elif findings or auditor_failed:
        status = "findings"
    else:
        status = "ok"

    if args.format == "json":
        rendered = json.dumps(
            {
                "status": status,
                "version": doc["version"],
                "profiles": doc["profiles"],
                "active_checks": len(checks),
                "inspected_files": stats["content_inspected_files"],
                "stats": stats,
                "findings": findings,
                "auditors": auditors,
            },
            indent=2,
            ensure_ascii=False,
        ) + "\n"
    elif args.format == "sarif":
        rendered = json.dumps(
            _render_sarif(findings, doc["version"], len(checks), stats),
            indent=2,
            ensure_ascii=False,
        ) + "\n"
    elif args.format == "review-prompt":
        scope = _discover_review_scope(args.project)
        rendered = _render_review_prompt(doc, len(checks), stats, findings, scope)
    else:
        rendered = _render_text(status, len(checks), stats, findings, auditors)

    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if status == "incomplete":
        return 2
    if args.fail_on != "none":
        threshold = SEVERITY_RANK[args.fail_on]
        if auditor_failed or any(SEVERITY_RANK.get(f["severity"], 0) >= threshold for f in findings):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
