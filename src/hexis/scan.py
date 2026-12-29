"""Hexis stack-aware security scanner and grounded security review brief generator."""
from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from hexis import core as hx

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "target", "dist", "build",
    ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".next", ".nuxt",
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
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", ".hexis.json",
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

ROUTE_RE = re.compile(
    r"@(app|router)\.(get|post|put|patch|delete|route)\s*\(|FastAPI\s*\(|APIRouter\s*\("
    r"|\b(Router::new|axum::|actix_web|HttpServer::new|app\.(get|post|put|delete)\s*\(|urlpatterns)\b"
)
AUTH_RE = re.compile(
    r"\b(OAuth2PasswordBearer|HTTPBearer|OAuth2|JWT|oidc|login_required|permission_required|"
    r"csrf|HttpOnly|SameSite|get_current_user|verify_token|authorize|Authorization)\b",
    re.I,
)
CORS_RE = re.compile(r"\b(CORSMiddleware|cors|Access-Control-Allow-Origin)\b")
VALIDATION_RE = re.compile(r"\b(HTTPException|BaseModel|Field\s*\(|Query\s*\(|zod|z\.object)\b")

BOUNDARY_CONTENT_SIGNALS: list[tuple[re.Pattern[str], str, int]] = [
    (re.compile(r"\b(httpx\.|reqwest::|fetch\s*\(|axios\.|aiohttp\.|ureq::)\b"), "external HTTP call", 5),
    (re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b.+\b(FROM|INTO|SET)\b|\bsqlx::|\brusqlite::|\bcursor\.execute\b", re.I), "database query", 5),
    (re.compile(r"\b(subprocess\.|Command::new|os\.system|eval\s*\(|exec\s*\(|pickle\.loads|yaml\.load)\b"), "OS/deserialization boundary", 5),
    (re.compile(r"\b(innerHTML|outerHTML|dangerouslySetInnerHTML|v-html|localStorage\.setItem)\b"), "DOM/browser storage sink", 5),
    (re.compile(r"\b(BaseSettings|SecretStr|SecretString|os\.environ|env::var)\b"), "config/credential handling", 4),
    (re.compile(r"\b(def |pub fn |export (default |async )?function )"), "public/module interface", 1),
]


def validate_project_dir(project_dir: Path) -> None:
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
    files: list[Path] = []
    excluded_generated = 0
    for path in sorted(project_dir.rglob("*")):
        rel = path.relative_to(project_dir)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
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


def load_checks(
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

    active = [chk for chk in by_id.values() if set(chk.get("profiles") or ["general"]) & active_tags]
    active.sort(key=lambda c: c["id"])
    return active


def _run_native_auditors(project_dir: Path, active_profiles: set[str]) -> list[dict[str, Any]]:
    """Invoke opt-in ecosystem auditors with accurate exit-code mapping (never audits CLI's own env)."""
    results: list[dict[str, Any]] = []
    # (tool_name, cmd, available, finding_exit_codes)
    candidates: list[tuple[str, list[str] | None, str | None, set[int]]] = []

    if "rust" in active_profiles and (project_dir / "Cargo.lock").is_file():
        if shutil.which("cargo-audit"):
            candidates.append(("cargo-audit", ["cargo", "audit", "--quiet"], None, {1}))
        else:
            candidates.append(("cargo-audit", None, "not_installed", {1}))

    if active_profiles & {"python", "fastapi", "django"}:
        if shutil.which("ruff"):
            candidates.append(("ruff-security", ["ruff", "check", "--select", "S", "."], None, {1}))
        else:
            candidates.append(("ruff-security", None, "not_installed", {1}))

        reqs = sorted(
            p for p in project_dir.glob("requirements*.txt") if p.is_file() and not p.is_symlink()
        )
        if not reqs:
            candidates.append(("pip-audit", None, "skipped_no_project_manifest", {1}))
        elif shutil.which("pip-audit"):
            cmd = ["pip-audit"]
            for r in reqs:
                cmd.extend(["-r", str(r)])
            candidates.append(("pip-audit", cmd, None, {1}))
        else:
            candidates.append(("pip-audit", None, "not_installed", {1}))

    if (active_profiles & {"web-ui", "vue3", "react"}) and (project_dir / "package-lock.json").is_file():
        if shutil.which("npm"):
            candidates.append(("npm-audit", ["npm", "audit", "--audit-level=moderate"], None, {1}))
        else:
            candidates.append(("npm-audit", None, "not_installed", {1}))

    for name, cmd, skip_status, finding_codes in candidates:
        if cmd is None:
            results.append({"tool": name, "status": skip_status or "not_installed", "output": ""})
            continue
        try:
            proc = subprocess.run(cmd, cwd=project_dir, capture_output=True, text=True, timeout=60, check=False)
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            if proc.returncode == 0:
                status = "ok"
            elif proc.returncode in finding_codes:
                status = "findings"
            else:
                status = "execution_error"
            results.append({
                "tool": name,
                "status": status,
                "exit_code": proc.returncode,
                "output": combined[:4000],
            })
        except subprocess.TimeoutExpired:
            results.append({"tool": name, "status": "timeout", "output": "auditor timed out after 60s"})
        except OSError as exc:
            results.append({"tool": name, "status": "execution_error", "output": str(exc)})
    return results


def discover_review_scope(project_dir: Path, max_files: int = 20) -> dict[str, Any]:
    files, excluded_generated = _iter_project_files(project_dir)
    scored_source: list[tuple[int, str, list[str], str]] = []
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

        auth_state = "not_route"
        try:
            raw = path.read_bytes()
            if len(raw) <= 512 * 1024 and b"\x00" not in raw[:2048]:
                text = raw.decode("utf-8", errors="ignore")
                has_route = bool(ROUTE_RE.search(text))
                has_auth = bool(AUTH_RE.search(text))
                has_cors = bool(CORS_RE.search(text))
                has_validation = bool(VALIDATION_RE.search(text))
                if has_route:
                    score += 7
                    if has_auth:
                        auth_state = "route_with_auth_indicators"
                        reasons.append("HTTP route(s) with in-file auth/access-control indicators (verify per-route enforcement)")
                    else:
                        auth_state = "route_no_infile_auth"
                        reasons.append("HTTP route(s) (no in-file auth indicators; verify whether public or externally protected)")
                elif has_auth:
                    score += 5
                    auth_state = "auth_logic"
                    reasons.append("authentication/authorization logic")
                if has_cors:
                    score += 2
                    reasons.append("HTTP CORS configuration")
                if has_validation:
                    score += 3
                    reasons.append("input validation / HTTP error handling")
                for rx, label, weight in BOUNDARY_CONTENT_SIGNALS:
                    if rx.search(text):
                        score += weight
                        if label not in reasons:
                            reasons.append(label)
        except OSError:
            reasons.append("unreadable")

        if not reasons:
            reasons.append("application source")
        scored_source.append((score, rel, reasons, auth_state))

    scored_source.sort(key=lambda item: (-item[0], item[1]))
    if len(scored_source) <= 15:
        included = scored_source
        omitted = 0
    else:
        included = scored_source[:max_files]
        omitted = len(scored_source) - len(included)

    return {
        "priority_files": [
            {"file": rel, "score": sc, "reasons": rs, "route_auth_status": auth_state}
            for sc, rel, rs, auth_state in included
        ],
        "omitted_source_files": omitted,
        "total_source_files": len(scored_source),
        "manifests": sorted(manifests),
        "excluded_generated_files": excluded_generated,
    }


def execute_scan(
    *,
    reference_path: Path,
    project_dir: Path,
    user_config_path: Path | None = None,
    external_checks_dir: Path | None = None,
    allow_empty_checks: bool = False,
    run_auditors: bool = False,
) -> dict[str, Any]:
    """Execute a complete Hexis security scan and return a unified ScanResult dict."""
    validate_project_dir(project_dir)
    ref = hx.load_reference(reference_path)
    doc = hx.extract(reference_path, project_dir, user_config_path)

    active_tags = set(doc["profiles"]) | {e["id"] for e in doc["library"]} | {
        e["id"].split("/", 1)[0] for e in doc["library"]
    }
    checks = load_checks(
        list(ref.get("checks") or []),
        external_checks_dir,
        project_dir / ".hexis" / "checks.d",
        active_tags,
    )
    if not checks and not allow_empty_checks:
        raise hx.HexisError(
            "no applicable security checks loaded (0 active checks). "
            "Verify hexis.json contains packaged checks or pass --allow-empty-checks explicitly."
        )

    files, excluded_generated = _iter_project_files(project_dir)
    findings: list[dict[str, Any]] = []
    filename_checked = 0
    content_inspected = 0
    skipped_unsupported_ext = 0
    skipped_binary_or_large = 0
    unreadable_files = 0
    has_file_forbid = any(c.get("kind") == "file_forbid" for c in checks)

    for path in files:
        rel_posix = path.relative_to(project_dir).as_posix()
        name = path.name
        is_test = _is_test_path(rel_posix)
        if has_file_forbid:
            filename_checked += 1

        for chk in checks:
            if chk.get("kind") == "file_forbid":
                globs = chk.get("globs") or ["*"]
                if _matches_any_glob(rel_posix, name, globs) and not (chk.get("skip_tests") and is_test):
                    findings.append({
                        "check_id": chk["id"],
                        "severity": chk.get("severity", "warning"),
                        "hexis_rule": chk.get("hexis_rule", ""),
                        "file": rel_posix,
                        "line": 1,
                        "message": chk.get("message", "Forbidden file present."),
                        "remediation": chk.get("remediation", ""),
                        "snippet": name,
                    })

        content_checks = [
            chk for chk in checks
            if chk.get("kind", "regex") in ("regex", "manifest_forbid")
            and _matches_any_glob(rel_posix, name, chk.get("globs") or ["*"])
            and not (chk.get("skip_tests") and is_test)
        ]
        if not content_checks:
            skipped_unsupported_ext += 1
            continue

        try:
            raw_bytes = path.read_bytes()
        except OSError:
            unreadable_files += 1
            continue

        if len(raw_bytes) > 2 * 1024 * 1024 or b"\x00" in raw_bytes[:4096]:
            skipped_binary_or_large += 1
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
                        findings.append({
                            "check_id": chk["id"],
                            "severity": chk.get("severity", "warning"),
                            "hexis_rule": chk.get("hexis_rule", ""),
                            "file": rel_posix,
                            "line": lineno,
                            "message": chk.get("message", "Security pattern matched."),
                            "remediation": chk.get("remediation", ""),
                            "snippet": line.strip()[:140],
                        })
            elif kind == "manifest_forbid":
                for pkg in (chk.get("packages") or []):
                    pkg_rx = re.compile(rf"(?m)(^|\s|\"|'){re.escape(pkg)}(\s*=|\"|'|\s|$)")
                    for lineno, line in enumerate(text.splitlines(), start=1):
                        if f"hexis-ignore: {chk['id']}" in line:
                            continue
                        if pkg_rx.search(line):
                            findings.append({
                                "check_id": chk["id"],
                                "severity": chk.get("severity", "error"),
                                "hexis_rule": chk.get("hexis_rule", ""),
                                "file": rel_posix,
                                "line": lineno,
                                "message": chk.get("message", f"Forbidden package {pkg!r} declared."),
                                "remediation": chk.get("remediation", ""),
                                "snippet": line.strip()[:140],
                            })

    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f["severity"], 0), f["file"], f["line"], f["check_id"]))
    auditors = _run_native_auditors(project_dir, set(doc["profiles"])) if run_auditors else []
    auditor_findings = any(a.get("status") == "findings" for a in auditors)
    auditor_errors = any(a.get("status") in ("execution_error", "timeout") for a in auditors)

    stats = {
        "discovered_files": len(files),
        "filename_checked_files": filename_checked,
        "content_inspected_files": content_inspected,
        "excluded_generated_files": excluded_generated,
        "skipped_files": skipped_unsupported_ext + skipped_binary_or_large,
        "skipped_unsupported_ext": skipped_unsupported_ext,
        "skipped_binary_or_large": skipped_binary_or_large,
        "unreadable_files": unreadable_files,
    }

    if not checks:
        status = "no_applicable_checks"
    elif unreadable_files > 0 or auditor_errors:
        status = "incomplete"
    elif findings or auditor_findings:
        status = "findings"
    elif stats["discovered_files"] == 0:
        status = "empty_scope"
    elif stats["content_inspected_files"] == 0:
        status = "filename_only_ok" if stats["filename_checked_files"] > 0 else "no_eligible_content"
    else:
        status = "ok"

    return {
        "status": status,
        "version": doc["version"],
        "profiles": doc["profiles"],
        "active_checks": len(checks),
        "inspected_files": content_inspected,
        "stats": stats,
        "findings": findings,
        "auditors": auditors,
        "_doc": doc,
        "_scope": discover_review_scope(project_dir),
    }


def render_text(result: dict[str, Any]) -> str:
    stats = result["stats"]
    lines = [
        f"hexis-scan: {result['status']} ({len(result['findings'])} findings, {result['active_checks']} active checks, "
        f"{stats['content_inspected_files']} content-inspected, {stats['discovered_files']} discovered, "
        f"{stats['skipped_files']} skipped [{stats['skipped_unsupported_ext']} ext, {stats['skipped_binary_or_large']} bin/size], "
        f"{stats['excluded_generated_files']} generated excluded, {stats['unreadable_files']} unreadable)."
    ]
    for f in result["findings"]:
        rule_ref = f" -> {f['hexis_rule']}" if f["hexis_rule"] else ""
        lines.append(
            f"{f['file']}:{f['line']} [{f['severity'].upper()}] ({f['check_id']}{rule_ref}) {f['message']}"
        )
        if f["remediation"]:
            lines.append(f"  fix: {f['remediation']}")
    if result["auditors"]:
        lines.append("\nEcosystem auditors:")
        for a in result["auditors"]:
            lines.append(f"  - {a['tool']}: {a['status']}")
            if a["status"] in ("findings", "execution_error", "timeout") and a.get("output"):
                lines.append(f"    {a['output'].splitlines()[0][:140]}")
    return "\n".join(lines) + "\n"


def render_sarif(result: dict[str, Any]) -> dict[str, Any]:
    rules_map: dict[str, dict[str, Any]] = {}
    sarif_results = []
    for f in result["findings"]:
        cid = f["check_id"]
        if cid not in rules_map:
            rules_map[cid] = {
                "id": cid,
                "shortDescription": {"text": f["message"]},
                "help": {"text": f["remediation"] or f["message"]},
                "properties": {"hexisRule": f["hexis_rule"]},
            }
        sarif_results.append({
            "ruleId": cid,
            "level": SARIF_LEVEL.get(f["severity"], "warning"),
            "message": {"text": f"{f['message']} ({f['hexis_rule']})" if f["hexis_rule"] else f["message"]},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": f["file"]},
                    "region": {"startLine": f["line"]},
                }
            }],
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "hexis-scan", "version": result["version"], "rules": list(rules_map.values())}},
            "properties": {"status": result["status"], "activeChecks": result["active_checks"], **result["stats"]},
            "results": sarif_results,
        }],
    }


def render_review_prompt(result: dict[str, Any]) -> str:
    doc = result["_doc"]
    scope = result["_scope"]
    stats = result["stats"]
    out: list[str] = [
        "# Hexis Security Review Brief\n\n",
        "This brief is a structured input to a human or AI security review. "
        "It does **not** mean a semantic security review or runtime test has occurred.\n\n",
        f"- **Hexis version**: `{doc['version']}`\n",
        f"- **Scan status**: `{result['status']}`\n",
        f"- **Active profiles**: {', '.join(doc['profiles'])}\n",
        f"- **Selected library entries**: {len(doc['library'])}\n",
        f"- **Static scan coverage**: {result['active_checks']} active checks; "
        f"{stats['content_inspected_files']} content-inspected, {stats['discovered_files']} discovered, "
        f"{stats['skipped_files']} skipped, {stats['excluded_generated_files']} generated Hexis files excluded, "
        f"{stats['unreadable_files']} unreadable\n\n",
    ]

    if doc["local_guidance"]:
        out.append("## 1. Project-Specific Guidance & Contracts\n\n")
        for item in doc["local_guidance"]:
            out.append(f"<!-- local:development-guidance.d/{item['name']} -->\n{item['text']}\n\n")

    out.append("## 2. Active Mandatory Policy & Rules\n\n")
    policy_lines: list[str] = []
    for rule in doc["rules"]:
        if rule["source"] in ("user", "project"):
            policy_lines.append(f"- **{rule['key']}** ({rule['source']}) — {rule['text']}\n")
        elif not rule["short_key"].startswith("doc-"):
            policy_lines.append(f"- **{rule['key']}** — {rule['text']}\n")
        else:
            prof = rule["key"].split(".", 1)[0]
            policy_lines.extend(hx.extract_mandatory_blocks(rule["text"], prof, ".hexis/context"))
    for entry in doc["library"]:
        if entry.get("status", "").lower() == "mandatory":
            policy_lines.append(
                f"- ({entry['id']}, {entry['source']}) **{entry['capability']}**: {entry['approved_package_or_implementation']}\n"
            )
            for r in entry.get("rules", []):
                policy_lines.append(f"  - {r}\n")
            if entry.get("verification"):
                policy_lines.append(f"  - *Verification*: {entry['verification']}\n")
            if entry.get("exceptions") and entry["exceptions"].strip().lower() != "none":
                policy_lines.append(f"  - *Exceptions*: {entry['exceptions']}\n")
    out.extend(policy_lines if policy_lines else ["- (No explicit mandatory rules found.)\n"])

    out.append("\n## 3. Static Scan Outcome\n\n")
    if result["status"] == "empty_scope":
        out.append("No inspectable files were found in this directory (`empty_scope`). Verify the target `--project` path.\n")
    elif result["status"] in ("filename_only_ok", "no_eligible_content"):
        out.append(
            f"Zero source files matched content checks (`{result['status']}`; "
            f"{stats['filename_checked_files']} filename-checked, {stats['skipped_files']} skipped). "
            "No source-code content verification occurred.\n"
        )
    elif not result["findings"]:
        out.append("No static pattern findings. Proceed to semantic review of the application files below.\n")
    else:
        for f in result["findings"]:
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
        "- Static checks cover known syntax sinks and secret patterns only; they do not verify runtime authorization, business logic, or transitive CVE exposure (run `hexis sbom` with an external vulnerability scanner for CVEs).\n"
    )
    return "".join(out)


def exit_code_for_result(result: dict[str, Any], *, fail_on: str = "error", strict: bool = False) -> int:
    status = result["status"]
    if status == "incomplete":
        return 2
    if strict and status in ("empty_scope", "filename_only_ok", "no_eligible_content"):
        return 1
    if fail_on != "none":
        threshold = SEVERITY_RANK[fail_on]
        if any(a.get("status") == "findings" for a in result["auditors"]):
            return 1
        if any(SEVERITY_RANK.get(f["severity"], 0) >= threshold for f in result["findings"]):
            return 1
    return 0
