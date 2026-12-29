#!/usr/bin/env python3
"""Standalone, zero-dependency Hexis LLM instruction extractor (Schema 3, Python 3.10+)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

MAX_BYTES = 512 * 1024
IDENT_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
LIB_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}/[a-zA-Z0-9_-]{1,80}$")
LIB_SELECTOR_RE = re.compile(r"^!?[a-zA-Z0-9_-]{1,80}/(\*|[a-zA-Z0-9_-]{1,80})$")
VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}$")
ALLOWED_LAYER_KEYS = {"version", "profiles", "library", "rules"}


class HexisError(Exception):
    """Raised when Hexis configuration, registry, or overrides are invalid."""


# ---------------------------------------------------------------------------
# Minimal stdlib YAML parser for Hexis manifest, bundle, and library files
# ---------------------------------------------------------------------------

def _unquote(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("[") and s.endswith("]"):
        return json.loads(s)
    if s == "{}":
        return {}
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return json.loads(s)
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s in ("true", "True"):
        return True
    if s in ("false", "False"):
        return False
    if re.fullmatch(r"-?[0-9]+", s):
        return int(s)
    return s


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or line[i - 1].isspace():
                return line[:i]
    return line


def _split_kv(text: str) -> tuple[str, str]:
    in_single = False
    in_double = False
    escaped = False
    for i, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if i + 1 == len(text) or text[i + 1].isspace():
                return text[:i].strip(), text[i + 1 :].strip()
    raise HexisError(f"Expected key: value in YAML line: {text!r}")


def parse_yaml(text: str) -> Any:
    """Parse the subset of YAML used by Hexis manifests, bundles, and library entries."""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.lstrip(" ")))

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        indent, content = lines[idx]
        if content.startswith("- ") or content == "-":
            items: list[Any] = []
            while idx < len(lines) and lines[idx][0] == indent and (
                lines[idx][1].startswith("- ") or lines[idx][1] == "-"
            ):
                rest = lines[idx][1][2:].strip() if lines[idx][1].startswith("- ") else ""
                idx += 1
                if not rest:
                    val, idx = parse_block(idx, indent + 1)
                    items.append(val)
                elif ":" in rest and not rest.startswith(('"', "'")):
                    try:
                        k, v = _split_kv(rest)
                    except HexisError:
                        items.append(_unquote(rest))
                        continue
                    obj: dict[str, Any] = {}
                    if v == "":
                        val, idx = parse_block(idx, indent + 2)
                        obj[k] = val
                    else:
                        obj[k] = _unquote(v)
                    while idx < len(lines) and lines[idx][0] > indent:
                        sub_indent, sub_content = lines[idx]
                        sk, sv = _split_kv(sub_content)
                        idx += 1
                        if sv == "":
                            if idx < len(lines) and lines[idx][0] > sub_indent:
                                sval, idx = parse_block(idx, sub_indent + 1)
                            else:
                                sval = []
                            obj[sk] = sval
                        else:
                            obj[sk] = _unquote(sv)
                    items.append(obj)
                else:
                    items.append(_unquote(rest))
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines) and lines[idx][0] == indent and not lines[idx][1].startswith("- "):
            k, v = _split_kv(lines[idx][1])
            idx += 1
            if v == "":
                if idx < len(lines) and lines[idx][0] > indent:
                    val, idx = parse_block(idx, indent + 1)
                else:
                    val = []
                mapping[k] = val
            else:
                mapping[k] = _unquote(v)
        return mapping, idx

    if not lines:
        return {}
    result, _ = parse_block(0, 0)
    return result


# ---------------------------------------------------------------------------
# Reference, registry, library overlay, and layer loading
# ---------------------------------------------------------------------------

def _read_bounded(path: Path) -> str:
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise HexisError(f"File exceeds {MAX_BYTES} bytes: {path}")
    return data.decode("utf-8")


def _validate_ident(value: str, label: str) -> None:
    if not isinstance(value, str) or not IDENT_RE.fullmatch(value):
        raise HexisError(f"Invalid {label}: {value!r}")


def _normalize_library_entry(entry_id: str, raw: dict[str, Any], source: str) -> dict[str, Any]:
    return {
        "id": entry_id,
        "source": source,
        "capability": str(raw.get("capability", "")),
        "status": str(raw.get("status", "")),
        "approved_package_or_implementation": str(raw.get("approved_package_or_implementation", "")),
        "reference_example": str(raw.get("reference_example", "")),
        "rules": [str(r) for r in (raw.get("rules") or [])],
        "verification": str(raw.get("verification", "")),
        "exceptions": str(raw.get("exceptions", "")),
    }


def load_reference(path: Path) -> dict[str, Any]:
    ref = json.loads(_read_bounded(path))
    schema = ref.get("schema")
    version = ref.get("version", "")
    profiles = ref.get("profiles", {})
    files = ref.get("files", {})
    if schema != 3 or not VERSION_RE.fullmatch(str(version)):
        raise HexisError(f"Unsupported Hexis schema {schema!r} or version {version!r} (expected schema 3)")
    if not files or "general" not in profiles:
        raise HexisError("Reference missing required files or 'general' profile")
    for profile, rules in profiles.items():
        _validate_ident(profile, "profile")
        if not rules:
            raise HexisError(f"Empty profile {profile!r}")
        for k, v in rules.items():
            _validate_ident(k, "rule key")
            if not isinstance(v, str) or not v.strip():
                raise HexisError(f"Empty rule {profile}.{k}")
    for lib_id in ref.get("library", {}):
        if not LIB_ID_RE.fullmatch(lib_id):
            raise HexisError(f"Invalid library id in reference: {lib_id!r}")
    return ref


def load_registry(ref: dict[str, Any]) -> dict[str, Any]:
    files = ref.get("files", {})
    if "manifest.yml" not in files:
        raise HexisError("Missing manifest.yml in Hexis reference")
    manifest = parse_yaml(files["manifest.yml"])
    if manifest.get("version") != ref["version"]:
        raise HexisError("Manifest version does not match reference version")
    layer_order = {layer["id"]: int(layer.get("order", 99)) for layer in manifest.get("layers", [])}
    bundles: dict[str, dict[str, Any]] = {}
    bundle_order: list[str] = []
    for idx, entry in enumerate(manifest.get("bundles", [])):
        bid = entry["id"]
        rel_path = entry["path"]
        _validate_ident(bid, "bundle id")
        meta = parse_yaml(files[f"{rel_path}/bundle.yml"])
        meta["rel_path"] = rel_path
        meta["manifest_index"] = idx
        meta["layer_order"] = layer_order.get(meta.get("layer", ""), 99)
        bundles[bid] = meta
        bundle_order.append(bid)
    return {"manifest": manifest, "bundles": bundles, "bundle_order": bundle_order}


def load_layer(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    data = json.loads(_read_bounded(path))
    if not isinstance(data, dict):
        raise HexisError(f"Expected JSON object in {path}")
    unknown = set(data.keys()) - ALLOWED_LAYER_KEYS
    if unknown:
        raise HexisError(f"Unknown keys in {path}: {', '.join(sorted(unknown))}")
    return data


def _resolve_bundles(registry: dict[str, Any], profiles: list[str]) -> list[str]:
    bundles = registry["bundles"]
    selected: set[str] = set()
    queue: list[str] = []
    for pid in profiles:
        target = "engineering-foundations" if pid == "general" else pid
        if target in bundles:
            queue.append(target)

    while queue:
        bid = queue.pop()
        if bid in selected:
            continue
        selected.add(bid)
        for req in bundles[bid].get("requires", []) or []:
            if req not in bundles:
                raise HexisError(f"Bundle {bid!r} requires unknown bundle {req!r}")
            if req not in selected:
                queue.append(req)

    ordered_bundles = sorted(
        selected,
        key=lambda bid: (bundles[bid]["layer_order"], bundles[bid]["manifest_index"]),
    )
    resolved = list(profiles)
    for bid in ordered_bundles:
        if bid not in resolved:
            resolved.append(bid)

    active_bundles = [bid for bid in resolved if bid in bundles]
    active_set = set(active_bundles)

    for bid in active_bundles:
        for conflict in bundles[bid].get("conflicts_with", []) or []:
            if conflict in active_set:
                raise HexisError(f"Conflicting bundles selected: {bid} and {conflict}")

    active_languages = {
        bid for bid in active_bundles if bundles[bid].get("layer") == "language"
    }
    for bid in active_bundles:
        compat = bundles[bid].get("compatible_languages", []) or []
        if compat and "any" not in compat and not (active_languages & set(compat)):
            raise HexisError(
                f"Bundle {bid!r} requires one of languages {compat}, "
                f"but active languages are {sorted(active_languages)}"
            )

    return resolved


def _overlay_library_dir(pool: dict[str, dict[str, Any]], lib_dir: Path, source: str) -> None:
    if not lib_dir.is_dir():
        return
    for path in sorted(lib_dir.rglob("*"), key=lambda p: p.as_posix()):
        if not path.is_file() or path.suffix.lower() not in (".yml", ".yaml"):
            continue
        rel = path.relative_to(lib_dir)
        if len(rel.parts) != 2:
            raise HexisError(f"Expected <group>/<slug>.yml under {lib_dir}, got {rel}")
        group, slug = rel.parts[0], rel.stem
        _validate_ident(group, "library group")
        _validate_ident(slug, "library slug")
        entry_id = f"{group}/{slug}"
        parsed = parse_yaml(_read_bounded(path))
        if not isinstance(parsed, dict):
            raise HexisError(f"Expected YAML mapping in {path}")
        pool[entry_id] = _normalize_library_entry(entry_id, parsed, source)


def _select_library(pool: dict[str, dict[str, Any]], selectors: list[str]) -> list[dict[str, Any]]:
    selected_ids: list[str] = []
    for selector in selectors:
        if not isinstance(selector, str) or not LIB_SELECTOR_RE.fullmatch(selector):
            raise HexisError(f"Invalid library selector: {selector!r}")
        exclude = selector.startswith("!")
        pattern = selector[1:] if exclude else selector
        group, slug = pattern.split("/", 1)
        if exclude:
            if slug == "*":
                prefix = f"{group}/"
                selected_ids = [sid for sid in selected_ids if not sid.startswith(prefix)]
            else:
                selected_ids = [sid for sid in selected_ids if sid != pattern]
        else:
            if slug == "*":
                prefix = f"{group}/"
                for lib_id in sorted(pool):
                    if lib_id.startswith(prefix) and lib_id not in selected_ids:
                        selected_ids.append(lib_id)
            else:
                if pattern not in pool:
                    raise HexisError(f"Unknown library entry: {pattern!r}")
                if pattern not in selected_ids:
                    selected_ids.append(pattern)
    return [pool[lib_id] for lib_id in selected_ids]


def _collect_dropins(dirs: list[Path], suffixes: tuple[str, ...]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    for d in dirs:
        if not d.is_dir():
            continue
        for entry in sorted(d.iterdir(), key=lambda p: p.name):
            if entry.is_file() and entry.suffix.lower() in suffixes:
                found.append((entry.name, entry))
    return found


def extract(
    reference_path: Path,
    project_dir: Path,
    user_config_path: Path | None = None,
) -> dict[str, Any]:
    ref = load_reference(reference_path)
    user_layer = load_layer(user_config_path)
    project_layer = load_layer(project_dir / ".hexis.json")

    pinned = project_layer.get("version") or user_layer.get("version")
    if pinned is not None and pinned != ref["version"]:
        raise HexisError(
            f"Pinned Hexis version {pinned} does not match reference {ref['version']}"
        )

    raw_profiles = project_layer.get("profiles")
    if raw_profiles is None:
        raw_profiles = user_layer.get("profiles")
    if raw_profiles is None:
        raw_profiles = ["general"]
    if not raw_profiles:
        raise HexisError("Choose at least one Hexis profile")
    if len(set(raw_profiles)) != len(raw_profiles):
        raise HexisError("Duplicate profile in selection")

    registry = load_registry(ref)
    profiles = _resolve_bundles(registry, list(raw_profiles))

    rules: dict[str, tuple[str, str]] = {}
    for profile in profiles:
        if profile not in ref["profiles"]:
            raise HexisError(f"Unknown Hexis profile: {profile}")
        for k, v in ref["profiles"][profile].items():
            rules[f"{profile}.{k}"] = (v, "reference")

    for source, layer in (("user", user_layer), ("project", project_layer)):
        for k, v in (layer.get("rules") or {}).items():
            if source == "user" and "." in k and k.split(".", 1)[0] not in profiles:
                continue
            if k not in rules or not isinstance(v, str) or not v.strip():
                raise HexisError(f"Unknown or empty Hexis override: {k}")
            rules[k] = (v, source)

    ordered_rules: list[dict[str, str]] = []
    files = ref.get("files", {})
    for profile in profiles:
        keys = sorted(ref["profiles"][profile].keys())
        md = next(
            (content for p, content in files.items() if p.endswith(f"/{profile}/development-guidance.md")),
            None,
        )
        if md is not None:
            keys.sort(key=lambda k: md.find(ref["profiles"][profile][k]) if ref["profiles"][profile][k] in md else sys.maxsize)
        for k in keys:
            full_key = f"{profile}.{k}"
            value, source = rules[full_key]
            ordered_rules.append({"key": full_key, "short_key": k, "source": source, "text": value})

    user_ext_dir = user_config_path.parent if user_config_path else None
    project_ext_dir = project_dir / ".hexis"

    # 1. Unified software library (upstream reference -> user overlay -> project overlay)
    pool: dict[str, dict[str, Any]] = {
        lib_id: _normalize_library_entry(lib_id, raw, "reference")
        for lib_id, raw in ref.get("library", {}).items()
    }
    if user_ext_dir is not None:
        _overlay_library_dir(pool, user_ext_dir / "library", "user")
    _overlay_library_dir(pool, project_ext_dir / "library", "project")

    library_selectors = project_layer.get("library")
    if library_selectors is None:
        library_selectors = user_layer.get("library") or []
    library_entries = _select_library(pool, list(library_selectors))

    # 2. Local development-guidance.d/*.md
    guidance_dirs = []
    if user_ext_dir is not None:
        guidance_dirs.append(user_ext_dir / "development-guidance.d")
    guidance_dirs.append(project_ext_dir / "development-guidance.d")
    local_guidance = [
        {"name": name, "text": _read_bounded(p).strip()}
        for name, p in _collect_dropins(guidance_dirs, (".md",))
    ]

    # 3. Local artifacts.d/*
    artifact_dirs = []
    if user_ext_dir is not None:
        artifact_dirs.append(user_ext_dir / "artifacts.d")
    artifact_dirs.append(project_ext_dir / "artifacts.d")
    local_artifacts = [
        {"name": name, "text": _read_bounded(p).strip()}
        for name, p in _collect_dropins(artifact_dirs, (".md", ".yml", ".yaml", ".txt"))
    ]

    return {
        "version": ref["version"],
        "profiles": profiles,
        "rules": ordered_rules,
        "local_guidance": local_guidance,
        "library": library_entries,
        "local_artifacts": local_artifacts,
    }


def render_markdown(doc: dict[str, Any]) -> str:
    out: list[str] = [f"## Hexis {doc['version']} · {', '.join(doc['profiles'])}\n\n"]
    for rule in doc["rules"]:
        if rule["short_key"].startswith("doc-"):
            out.append(f"\n<!-- {rule['key']} ({rule['source']}) -->\n{rule['text']}\n")
        else:
            out.append(f"- **{rule['key']}** ({rule['source']}) — {rule['text']}\n")

    if doc["local_guidance"]:
        out.append("\n### Local development guidance\n")
        for item in doc["local_guidance"]:
            out.append(f"\n<!-- local:development-guidance.d/{item['name']} -->\n{item['text']}\n")

    if doc["library"]:
        out.append("\n### Software library\n\n")
        for entry in doc["library"]:
            out.append(
                f"- **{entry['id']}** ({entry['source']}) · {entry['capability']} "
                f"({entry['status']}) — "
                f"{entry['approved_package_or_implementation']}\n"
            )
            for rule_text in entry.get("rules", []) or []:
                out.append(f"  - {rule_text}\n")

    if doc["local_artifacts"]:
        out.append("\n### Local artifacts\n")
        for item in doc["local_artifacts"]:
            out.append(f"\n<!-- local:artifacts.d/{item['name']} -->\n{item['text']}\n")

    return "".join(out)


def default_user_config() -> Path | None:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    candidate = base / "hexis" / "hexis.json"
    return candidate if candidate.exists() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract compiled LLM engineering instructions from a Hexis reference and project overrides."
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "hexis.json",
        help="Path to hexis.json reference file",
    )
    parser.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Project directory containing .hexis.json and optional .hexis/ drop-ins",
    )
    parser.add_argument(
        "--user-config",
        type=Path,
        default=None,
        help="Optional user-level hexis.json (defaults to ~/.config/hexis/hexis.json if present)",
    )
    parser.add_argument(
        "--no-user-config",
        action="store_true",
        help="Ignore user-level configuration for reproducible/CI runs",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write output to a file instead of stdout",
    )
    args = parser.parse_args(argv)

    user_cfg = None if args.no_user_config else (args.user_config or default_user_config())
    try:
        doc = extract(args.reference, args.project, user_cfg)
    except HexisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    rendered = (
        json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
        if args.format == "json"
        else render_markdown(doc)
    )
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
