"""CycloneDX 1.5 SBOM generator with multi-ecosystem lockfile parsers and explicit coverage."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "target", "dist", "build",
    ".venv", "venv", "__pycache__", ".hexis", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".next", ".nuxt", "vendor",
}

EXACT_REQ_RE = re.compile(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*==\s*([A-Za-z0-9][A-Za-z0-9_.+-]*)$")


def _purl(ecosystem: str, name: str, version: str) -> str:
    encoded_name = quote(name, safe="@/")
    encoded_ver = quote(version, safe=".-_+")
    return f"pkg:{ecosystem}/{encoded_name}@{encoded_ver}" if version else f"pkg:{ecosystem}/{encoded_name}"


def _iter_manifests(project_dir: Path) -> tuple[list[Path], list[Path]]:
    """Return (lockfiles_and_requirements, declaration_manifests)."""
    lock_names = {
        "Cargo.lock", "uv.lock", "package-lock.json", "pnpm-lock.yaml",
        "yarn.lock", "bun.lock", "bun.lockb",
    }
    decl_names = {"Cargo.toml", "pyproject.toml", "package.json"}
    locks: list[Path] = []
    decls: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        rel = path.relative_to(project_dir)
        if any(p in SKIP_DIRS for p in rel.parts[:-1]):
            continue
        if path.is_file() and not path.is_symlink():
            if path.name in lock_names or (path.name.startswith("requirements") and path.name.endswith(".txt")):
                locks.append(path)
            elif path.name in decl_names:
                decls.append(path)
    return locks, decls


def _parse_cargo_lock(path: Path) -> list[tuple[str, str, str]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out: list[tuple[str, str, str]] = []
    for pkg in data.get("package", []):
        name, ver = pkg.get("name", ""), pkg.get("version", "")
        if name and ver and pkg.get("source"):
            out.append(("cargo", name, ver))
    return out


def _parse_uv_lock(path: Path) -> list[tuple[str, str, str]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out: list[tuple[str, str, str]] = []
    for pkg in data.get("package", []):
        name, ver = pkg.get("name", ""), pkg.get("version", "")
        src = pkg.get("source") or {}
        if name and ver and (src.get("registry") or src.get("url") or src.get("git")):
            out.append(("pypi", name.lower(), ver))
    return out


def _parse_requirements(path: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return (exact_pins, unpinned_or_unsupported_lines)."""
    out: list[tuple[str, str, str]] = []
    unpinned: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        # Strip environment markers (`; python_version < ...`)
        spec = line.split(";", 1)[0].strip()
        if not spec:
            continue
        if spec.startswith("-"):
            if spec.startswith(("-r ", "--requirement ", "-c ", "--constraint ", "-e ", "--editable ")):
                unpinned.append(spec)
            continue
        m = EXACT_REQ_RE.fullmatch(spec)
        if m:
            ver = m.group(2)
            if "*" in ver or ver.endswith("."):
                unpinned.append(spec)
            else:
                out.append(("pypi", m.group(1).lower(), ver))
        else:
            unpinned.append(spec)
    return out, unpinned


def _parse_npm_lock(path: Path) -> list[tuple[str, str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or ("packages" not in data and "dependencies" not in data and "lockfileVersion" not in data):
        raise ValueError("Missing npm lockfile fields")
    out: list[tuple[str, str, str]] = []
    packages = data.get("packages")
    if isinstance(packages, dict):
        for key, meta in packages.items():
            if not key or not isinstance(meta, dict) or meta.get("link"):
                continue
            ver = str(meta.get("version", "")).strip()
            name = str(meta.get("name") or key.split("node_modules/")[-1]).strip()
            if name and ver:
                out.append(("npm", name, ver))
        return out

    def walk_deps(deps: dict[str, Any]) -> None:
        for name, meta in deps.items():
            if isinstance(meta, dict):
                ver = str(meta.get("version", "")).strip()
                if name and ver:
                    out.append(("npm", name, ver))
                if isinstance(meta.get("dependencies"), dict):
                    walk_deps(meta["dependencies"])

    if isinstance(data.get("dependencies"), dict):
        walk_deps(data["dependencies"])
    return out


def _parse_pnpm_pkg_key(raw_key: str) -> tuple[str, str] | None:
    k = raw_key.strip().strip("'\"")
    if k.startswith("/"):
        k = k[1:]
    if "(" in k:
        k = k.split("(", 1)[0]
    if not k or k.startswith("link:") or k.startswith("file:"):
        return None
    at_idx = k.rfind("@")
    if at_idx <= 0:
        return None
    name, ver = k[:at_idx], k[at_idx + 1 :]
    if not name or not ver or ":" in ver:
        return None
    return name, ver


def _parse_pnpm_lock(path: Path) -> list[tuple[str, str, str]]:
    text = path.read_text(encoding="utf-8")
    if not re.search(r"(?m)^lockfileVersion:\s*['\"]?\d+(\.\d+)?['\"]?\s*$", text):
        raise ValueError("Missing or invalid 'lockfileVersion' header in pnpm-lock.yaml")
    # Basic YAML structural sanity check (unclosed brackets/braces on non-comment lines)
    for lineno, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.split("#", 1)[0].strip()
        if not stripped:
            continue
        if stripped.count("[") != stripped.count("]") or stripped.count("{") != stripped.count("}"):
            raise ValueError(f"Unbalanced brackets/braces on line {lineno}")

    out: list[tuple[str, str, str]] = []
    in_section = False
    section_indent = 0
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 0:
            in_section = stripped in ("packages:", "snapshots:")
            section_indent = 0
            continue
        if in_section:
            if section_indent == 0:
                section_indent = indent
            if indent == section_indent and stripped.endswith(":"):
                parsed = _parse_pnpm_pkg_key(stripped[:-1])
                if parsed:
                    out.append(("npm", parsed[0], parsed[1]))
    return out


def _parse_yarn_v1_text(text: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    current_names: list[str] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" ") and raw.rstrip().endswith(":"):
            header = raw.rstrip()[:-1]
            names: list[str] = []
            for spec in header.split(","):
                s = spec.strip().strip('"')
                if not s:
                    continue
                if "@npm:" in s:
                    real = s.split("@npm:", 1)[1]
                    at = real.rfind("@")
                    names.append(real[:at] if at > 0 else real)
                else:
                    at = s.rfind("@")
                    if at > 0:
                        names.append(s[:at])
            current_names = list(dict.fromkeys(names))
        elif current_names and raw.strip().startswith("version "):
            ver = raw.strip()[len("version ") :].strip().strip('"')
            if ver:
                for n in current_names:
                    out.append(("npm", n, ver))
            current_names = []
    return out


def _parse_yarn_berry_text(text: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    cur_res: str | None = None
    cur_ver: str | None = None

    def flush() -> None:
        nonlocal cur_res, cur_ver
        if cur_res and cur_ver and "@workspace:" not in cur_res:
            m = re.match(r"^(@?[^@]+)@npm:(.+)$", cur_res)
            if m:
                out.append(("npm", m.group(1), cur_ver))
        cur_res = None
        cur_ver = None

    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" ") and raw.rstrip().endswith(":"):
            flush()
        elif raw.startswith("  version:"):
            cur_ver = raw.split(":", 1)[1].strip().strip('"')
        elif raw.startswith("  resolution:"):
            cur_res = raw.split(":", 1)[1].strip().strip('"')
    flush()
    return out


def _parse_yarn_lock(path: Path) -> tuple[str, list[tuple[str, str, str]]]:
    text = path.read_text(encoding="utf-8")
    if "__metadata:" in text:
        return "yarn-berry", _parse_yarn_berry_text(text)
    if "yarn lockfile v1" in text or re.search(r'(?m)^\s+version\s+"', text):
        return "yarn-classic-v1", _parse_yarn_v1_text(text)
    raise ValueError("Unrecognized yarn.lock format")


def _strip_jsonc(text: str) -> str:
    out: list[str] = []
    in_str = False
    esc = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "/":
                while i < n and text[i] != "\n":
                    i += 1
            else:
                out.append(ch)
                i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _parse_bun_text_lock(path: Path) -> list[tuple[str, str, str]]:
    data = json.loads(_strip_jsonc(path.read_text(encoding="utf-8")))
    packages = data.get("packages") or {}
    if not isinstance(packages, dict):
        raise ValueError("Expected 'packages' object in bun.lock")
    out: list[tuple[str, str, str]] = []
    for _key, entry in packages.items():
        if not isinstance(entry, list) or not entry:
            continue
        spec = str(entry[0]).strip()
        if "@workspace:" in spec or spec.startswith("workspace:"):
            continue
        at = spec.rfind("@")
        if at > 0:
            name, ver = spec[:at], spec[at + 1 :]
            if name and ver:
                out.append(("npm", name, ver))
    return out


def _parse_bun_binary_lock(path: Path, allow_bun_adapter: bool) -> tuple[str, list[tuple[str, str, str]], str]:
    if not allow_bun_adapter:
        return (
            "unsupported",
            [],
            "Legacy binary bun.lockb requires Bun to decode. Convert to text 'bun.lock' (Bun 1.2+) or re-run with --allow-bun-adapter.",
        )
    bun_bin = shutil.which("bun")
    if not bun_bin:
        return (
            "unsupported",
            [],
            "Legacy binary bun.lockb: --allow-bun-adapter was set, but 'bun' is not installed on PATH.",
        )
    with tempfile.TemporaryDirectory() as td:
        tmp_lock = Path(td) / "bun.lockb"
        shutil.copy2(path, tmp_lock)
        try:
            proc = subprocess.run([bun_bin, str(tmp_lock)], cwd=td, capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode != 0 or not proc.stdout.strip():
                return ("malformed", [], f"bun failed to decode bun.lockb (exit {proc.returncode})")
            return ("supported", _parse_yarn_v1_text(proc.stdout), "decoded via isolated read-only bun adapter")
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ("malformed", [], f"bun adapter failed: {exc}")


def _decl_has_dependencies(path: Path) -> tuple[str, bool]:
    """Return (ecosystem, has_declared_deps) for Cargo.toml / pyproject.toml / package.json."""
    name = path.name
    try:
        text = path.read_text(encoding="utf-8")
        if name == "package.json":
            data = json.loads(text)
            if isinstance(data, dict):
                deps = dict(data.get("dependencies") or {})
                deps.update(data.get("devDependencies") or {})
                return "npm", bool(deps)
        elif name == "Cargo.toml":
            data = tomllib.loads(text)
            has = any(bool(data.get(sec)) for sec in ("dependencies", "dev-dependencies", "build-dependencies"))
            return "cargo", has
        elif name == "pyproject.toml":
            data = tomllib.loads(text)
            proj = data.get("project") or {}
            has = bool(proj.get("dependencies")) or any(
                bool(v) for v in (proj.get("optional-dependencies") or {}).values() if isinstance(v, list)
            )
            return "pypi", has
    except (OSError, json.JSONDecodeError, tomllib.TOMLDecodeError):
        pass
    return "unknown", False


def _has_covering_lock(decl_path: Path, ecosystem: str, project_dir: Path, lock_dirs_by_eco: dict[str, set[Path]]) -> bool:
    eco_dirs = lock_dirs_by_eco.get(ecosystem, set())
    cur = decl_path.parent
    root_res = project_dir.resolve()
    while True:
        if cur in eco_dirs:
            return True
        if cur.resolve() == root_res or cur == cur.parent:
            break
        cur = cur.parent
    return False


def generate_sbom(
    project_dir: Path,
    doc: dict[str, Any] | None,
    *,
    allow_bun_adapter: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Generate a CycloneDX 1.5 SBOM and an explicit per-manifest coverage report."""
    lockfiles, decl_manifests = _iter_manifests(project_dir)
    manifest_reports: list[dict[str, Any]] = []
    lock_dirs_by_eco: dict[str, set[Path]] = {}
    by_purl: dict[str, tuple[str, str, str, set[str]]] = {}

    for path in lockfiles:
        rel = path.relative_to(project_dir).as_posix()
        name = path.name
        status = "supported"
        coverage_kind = "lockfile"
        fmt = name
        eco = "unknown"
        note = ""
        parsed: list[tuple[str, str, str]] = []

        try:
            if name == "Cargo.lock":
                eco, fmt = "cargo", "cargo-lock"
                parsed = _parse_cargo_lock(path)
            elif name == "uv.lock":
                eco, fmt = "pypi", "uv-lock"
                parsed = _parse_uv_lock(path)
            elif name.startswith("requirements") and name.endswith(".txt"):
                eco, fmt, coverage_kind = "pypi", "requirements-txt", "direct_pins"
                parsed, unpinned = _parse_requirements(path)
                if unpinned:
                    status = "partial" if parsed else "unsupported"
                    note = f"Unpinned or unsupported requirement entries omitted: {', '.join(unpinned[:5])}"
                else:
                    note = "Direct pinned requirements only; transitive dependencies are not resolved."
            elif name == "package-lock.json":
                eco, fmt = "npm", "npm-lock"
                parsed = _parse_npm_lock(path)
            elif name == "pnpm-lock.yaml":
                eco, fmt = "npm", "pnpm-lock"
                parsed = _parse_pnpm_lock(path)
            elif name == "yarn.lock":
                eco = "npm"
                fmt, parsed = _parse_yarn_lock(path)
            elif name == "bun.lock":
                eco, fmt = "npm", "bun-text-lock"
                parsed = _parse_bun_text_lock(path)
            elif name == "bun.lockb":
                eco, fmt = "npm", "bun-binary-lockb"
                status, parsed, note = _parse_bun_binary_lock(path, allow_bun_adapter)
                if status != "supported":
                    coverage_kind = "none"
        except Exception as exc:
            status = "malformed"
            coverage_kind = "none"
            note = f"Failed to parse {rel}: {exc}"

        if status == "supported" and not parsed:
            status = "empty"
            note = note or "Manifest parsed cleanly but declared 0 pinned external dependencies."

        if eco != "unknown":
            lock_dirs_by_eco.setdefault(eco, set()).add(path.parent)

        for p_eco, p_name, p_ver in parsed:
            purl = _purl(p_eco, p_name, p_ver)
            if purl not in by_purl:
                by_purl[purl] = (p_eco, p_name, p_ver, set())
            by_purl[purl][3].add(rel)

        manifest_reports.append({
            "manifest": rel,
            "ecosystem": eco,
            "format": fmt,
            "coverage_kind": coverage_kind,
            "status": status,
            "component_count": len(parsed),
            "note": note,
        })

    # Detect unlocked workspaces / subprojects with declared dependencies and no covering lockfile
    for decl in decl_manifests:
        eco, has_deps = _decl_has_dependencies(decl)
        if not has_deps or eco == "unknown":
            continue
        if not _has_covering_lock(decl, eco, project_dir, lock_dirs_by_eco):
            rel = decl.relative_to(project_dir).as_posix()
            manifest_reports.append({
                "manifest": rel,
                "ecosystem": eco,
                "format": decl.name,
                "coverage_kind": "none",
                "status": "missing_lockfile",
                "component_count": 0,
                "note": f"Declared {eco} dependencies in {rel} have no covering lockfile in this directory or workspace root.",
            })

    components: list[dict[str, Any]] = []
    for purl in sorted(by_purl):
        _eco, cname, cver, manifests = by_purl[purl]
        components.append({
            "type": "library",
            "name": cname,
            "version": cver,
            "purl": purl,
            "properties": [{"name": "hexis:manifest", "value": m} for m in sorted(manifests)],
        })

    bad_statuses = {"unsupported", "malformed", "partial", "missing_lockfile"}
    good_statuses = {"supported", "empty"}
    has_bad = any(r["status"] in bad_statuses for r in manifest_reports)
    has_good = any(r["status"] in good_statuses for r in manifest_reports) or bool(components)

    if not manifest_reports:
        overall_coverage = "empty"
    elif has_bad and has_good:
        overall_coverage = "partial"
    elif has_bad:
        overall_coverage = "unsupported"
    else:
        overall_coverage = "complete"

    meta_props = [
        {"name": "hexis:coverage_status", "value": overall_coverage},
        {"name": "hexis:manifests_total", "value": str(len(manifest_reports))},
        {"name": "hexis:manifests_incomplete", "value": str(sum(1 for r in manifest_reports if r["status"] in bad_statuses))},
    ]
    if doc is not None:
        meta_props.append({"name": "hexis:version", "value": doc["version"]})
        meta_props.append({"name": "hexis:profiles", "value": ",".join(doc["profiles"])})
        meta_props.append({"name": "hexis:library_count", "value": str(len(doc["library"]))})

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": [{"name": "hexis", "version": doc["version"] if doc else "0.4.0"}],
            "component": {
                "type": "application",
                "name": project_dir.resolve().name,
                "properties": meta_props,
            },
        },
        "components": components,
    }
    coverage = {
        "status": overall_coverage,
        "total_components": len(components),
        "manifests": manifest_reports,
    }
    return sbom, coverage
