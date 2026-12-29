"""Predictable, offline, read-only stack detection for Hexis."""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "target", "dist", "build",
    ".venv", "venv", "__pycache__", ".hexis", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".next", ".nuxt",
}

CONFLICT_PAIRS = [
    ("fastapi", "django"),
    ("vue3", "react"),
    ("gpui", "egui"),
]


def _iter_manifests(project_dir: Path, max_depth: int = 3) -> list[Path]:
    found: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        rel = path.relative_to(project_dir)
        if len(rel.parts) > max_depth:
            continue
        if any(p in SKIP_DIRS for p in rel.parts[:-1]):
            continue
        if path.is_file() and not path.is_symlink():
            found.append(path)
    return found


def _read_text_safe(path: Path) -> str:
    try:
        raw = path.read_bytes()
        if len(raw) > 1024 * 1024:
            return ""
        return raw.decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _is_vue3_spec(spec: str) -> bool:
    s = str(spec).strip().lower()
    if not s:
        return False
    if s in ("latest", "*", "next"):
        return True
    m = re.search(r"(\d+)", s)
    return bool(m and int(m.group(1)) >= 3)


def _extract_py_dep_names(dep_strs: list[str]) -> set[str]:
    names: set[str] = set()
    for raw in dep_strs:
        s = str(raw).split(";", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_.-]+)", s)
        if m:
            names.add(m.group(1).lower().replace("_", "-"))
    return names


def detect_stack(project_dir: Path, registry: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detect languages, frameworks, add-ons, package managers, and ambiguities without executing code."""
    if not project_dir.exists() or not project_dir.is_dir():
        raise ValueError(f"Project directory not found: {project_dir}")

    evidence: dict[str, list[str]] = {}
    package_managers: list[str] = []
    warnings: list[str] = []
    existing_hexis = (project_dir / ".hexis.json").is_file()

    def add(bundle: str, reason: str) -> None:
        lst = evidence.setdefault(bundle, [])
        if reason not in lst:
            lst.append(reason)

    files = _iter_manifests(project_dir)
    js_lockfiles: list[str] = []

    for path in files:
        rel = path.relative_to(project_dir).as_posix()
        name = path.name

        # --- Rust ---
        if name == "Cargo.toml":
            add("rust", f"Cargo manifest: {rel}")
            try:
                data = tomllib.loads(_read_text_safe(path))
            except tomllib.TOMLDecodeError:
                data = {}
            deps: set[str] = set()
            for sec in ("dependencies", "dev-dependencies", "build-dependencies"):
                deps.update((data.get(sec) or {}).keys())
            ws_deps = (data.get("workspace") or {}).get("dependencies") or {}
            deps.update(ws_deps.keys())
            if "gpui" in deps or "gpui-component" in deps:
                add("gpui", f"gpui dependency in {rel}")
                add("rust-ui", f"implied by gpui in {rel}")
                add("ui-foundations", f"implied by gpui in {rel}")
            if "egui" in deps or "eframe" in deps:
                add("egui", f"egui/eframe dependency in {rel}")
                add("rust-ui", f"implied by egui in {rel}")
                add("ui-foundations", f"implied by egui in {rel}")
            if "vaultrs" in deps:
                add("vault", f"vaultrs dependency in {rel}")
            if "rdkafka" in deps or "rskafka" in deps:
                add("kafka", f"Kafka crate in {rel}")
            if "clickhouse" in deps or "klickhouse" in deps:
                add("clickhouse", f"ClickHouse crate in {rel}")
            if "mysql_async" in deps or "mysql" in deps:
                add("mariadb", f"MySQL/MariaDB crate in {rel}")
        elif name == "Cargo.lock" and "cargo" not in package_managers:
            package_managers.append("cargo")

        # --- Python ---
        elif name == "pyproject.toml":
            text = _read_text_safe(path)
            try:
                data = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                data = {}
            proj = data.get("project") or {}
            if proj or "tool" in data:
                add("python", f"Python manifest: {rel}")
            dep_strs = list(proj.get("dependencies") or [])
            for grp in (proj.get("optional-dependencies") or {}).values():
                if isinstance(grp, list):
                    dep_strs.extend(grp)
            dep_names = _extract_py_dep_names(dep_strs)
            if "fastapi" in dep_names:
                add("fastapi", f"fastapi declared in {rel}")
            if "django" in dep_names:
                add("django", f"django declared in {rel}")
            if "hvac" in dep_names:
                add("vault", f"hvac declared in {rel}")
            if dep_names & {"confluent-kafka", "aiokafka", "kafka-python"}:
                add("kafka", f"Kafka client declared in {rel}")
            if dep_names & {"clickhouse-connect", "asynch"}:
                add("clickhouse", f"ClickHouse client declared in {rel}")
            if dep_names & {"asyncmy", "aiomysql", "mysqlclient", "pymysql"}:
                add("mariadb", f"MariaDB/MySQL driver declared in {rel}")
        elif name == "uv.lock":
            add("python", f"uv lockfile: {rel}")
            if "uv" not in package_managers:
                package_managers.append("uv")
        elif name.startswith("requirements") and name.endswith(".txt"):
            text = _read_text_safe(path)
            if text.strip():
                add("python", f"Python requirements: {rel}")
            req_names = _extract_py_dep_names([
                ln.split("#", 1)[0].strip()
                for ln in text.splitlines()
                if ln.split("#", 1)[0].strip() and not ln.strip().startswith("-")
            ])
            if "fastapi" in req_names:
                add("fastapi", f"fastapi in {rel}")
            if "django" in req_names:
                add("django", f"django in {rel}")
            if "hvac" in req_names:
                add("vault", f"hvac in {rel}")
            if req_names & {"confluent-kafka", "aiokafka"}:
                add("kafka", f"Kafka client in {rel}")
            if req_names & {"clickhouse-connect", "asynch"}:
                add("clickhouse", f"ClickHouse client in {rel}")
            if req_names & {"asyncmy", "aiomysql", "mysqlclient", "pymysql"}:
                add("mariadb", f"MariaDB/MySQL driver in {rel}")
        elif name == "manage.py":
            text = _read_text_safe(path)
            if "django" in text.lower():
                add("python", f"Django manage.py: {rel}")
                add("django", f"Django manage.py: {rel}")

        # --- Node / Web UI ---
        elif name == "package.json":
            try:
                data = json.loads(_read_text_safe(path))
            except json.JSONDecodeError:
                data = {}
            if isinstance(data, dict):
                dep_map: dict[str, str] = {}
                for sec in ("dependencies", "devDependencies"):
                    for k, v in (data.get(sec) or {}).items():
                        dep_map[k] = str(v)
                deps = set(dep_map.keys())
                if deps or data.get("scripts"):
                    add("web-ui", f"Node/Web manifest: {rel}")
                    add("ui-foundations", f"implied by web-ui in {rel}")
                if "vue" in dep_map:
                    if _is_vue3_spec(dep_map["vue"]):
                        add("vue3", f"vue ({dep_map['vue']}) dependency in {rel}")
                    else:
                        warnings.append(
                            f"Unsupported Vue version ({dep_map['vue']}) in {rel}; skipping 'vue3' bundle."
                        )
                if "react" in deps or "react-dom" in deps:
                    add("react", f"react dependency in {rel}")
        elif name == "package-lock.json":
            js_lockfiles.append(rel)
            if "npm" not in package_managers:
                package_managers.append("npm")
        elif name == "pnpm-lock.yaml":
            js_lockfiles.append(rel)
            if "pnpm" not in package_managers:
                package_managers.append("pnpm")
        elif name == "yarn.lock":
            js_lockfiles.append(rel)
            if "yarn" not in package_managers:
                package_managers.append("yarn")
        elif name in ("bun.lock", "bun.lockb"):
            js_lockfiles.append(rel)
            if "bun" not in package_managers:
                package_managers.append("bun")

        # --- Docker Compose add-on hints ---
        elif name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            text = _read_text_safe(path).lower()
            if re.search(r"image:\s*.*hashicorp/vault|image:\s*vault\b", text):
                add("vault", f"Vault service in {rel}")
            if re.search(r"image:\s*.*(kafka|redpanda)", text):
                add("kafka", f"Kafka/Redpanda service in {rel}")
            if re.search(r"image:\s*.*clickhouse", text):
                add("clickhouse", f"ClickHouse service in {rel}")
            if re.search(r"image:\s*.*mariadb", text):
                add("mariadb", f"MariaDB service in {rel}")

    # Check competing JS lockfiles at the same directory level
    js_pms = [pm for pm in package_managers if pm in ("npm", "pnpm", "yarn", "bun")]
    if len(js_pms) > 1:
        warnings.append(
            f"Competing JavaScript lockfiles detected ({', '.join(js_lockfiles)}); standardize on one package manager."
        )

    detected_bundles = set(evidence.keys())
    ambiguities: list[dict[str, Any]] = []
    for a, b in CONFLICT_PAIRS:
        if a in detected_bundles and b in detected_bundles:
            ambiguities.append({
                "conflict": [a, b],
                "reason": f"Both '{a}' and '{b}' were detected in {project_dir}.",
                "evidence": {a: evidence[a], b: evidence[b]},
                "action": f"Pass --project <subdir> to scope to one app, or choose explicitly with --profiles general,{a} (or --profiles general,{b}).",
            })

    # Match to a preset if unambiguous
    recommended_preset: str | None = None
    recommended_profiles: list[str] = ["general"]
    if not ambiguities:
        core_set = detected_bundles - {"vault", "kafka", "clickhouse", "mariadb"}
        if "fastapi" in core_set and "vue3" in core_set:
            recommended_preset = "fastapi-vue3-fullstack"
        elif "gpui" in core_set:
            recommended_preset = "rust-gpui-desktop"
        elif "egui" in core_set:
            recommended_preset = "rust-egui-desktop"
        elif "fastapi" in core_set:
            recommended_preset = "python-fastapi-service"
        elif "django" in core_set:
            recommended_preset = "python-django-app"
        elif "vue3" in core_set:
            recommended_preset = "vue3-web-app"
        elif "react" in core_set:
            recommended_preset = "react-web-app"
        elif "rust" in core_set and not ({"python", "web-ui"} & core_set):
            recommended_preset = "rust-backend-service"
        elif "web-ui" in core_set and not ({"rust", "python"} & core_set):
            recommended_preset = "node-basic-ui"

        # Deterministic profile list: foundations/languages/frameworks/addons
        order = [
            "ui-foundations", "rust", "rust-ui", "python", "web-ui",
            "gpui", "egui", "fastapi", "django", "vue3", "react",
            "vault", "kafka", "clickhouse", "mariadb",
        ]
        for bid in order:
            if bid in detected_bundles and bid not in recommended_profiles:
                recommended_profiles.append(bid)

    return {
        "project": str(project_dir),
        "existing_hexis_config": existing_hexis,
        "ambiguous": bool(ambiguities),
        "ambiguities": ambiguities,
        "warnings": warnings,
        "package_managers": package_managers,
        "recommended_preset": recommended_preset,
        "recommended_profiles": recommended_profiles,
        "evidence": evidence,
    }
