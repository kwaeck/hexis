"""Core Hexis reference loader, resolver, and renderer (Schemas 3 & 4, zero dependencies)."""
from __future__ import annotations

import importlib.resources
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

MAX_BYTES = 512 * 1024
DEFAULT_COMPACT_BUDGET = 24 * 1024
IDENT_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
LIB_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}/[a-zA-Z0-9_-]{1,80}$")
LIB_SELECTOR_RE = re.compile(r"^!?[a-zA-Z0-9_-]{1,80}/(\*|[a-zA-Z0-9_-]{1,80})$")
VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}$")
ALLOWED_LAYER_KEYS = {"version", "profiles", "library", "rules"}
ARTIFACT_LINK_RE = re.compile(r"(\[[^\]]+\]\()(artifacts/[^)\s]+)(\))")


class HexisError(Exception):
    """Raised when Hexis configuration, registry, budget, or overrides are invalid."""


def default_reference_path() -> Path:
    """Locate the packaged hexis.json independently of CWD or checkout layout."""
    try:
        res = importlib.resources.files("hexis.data").joinpath("hexis.json")
        if res.is_file():
            return Path(str(res))
    except (ModuleNotFoundError, FileNotFoundError, TypeError):
        pass
    # Source checkout fallback
    candidate = Path(__file__).resolve().parents[2] / "hexis.json"
    if candidate.is_file():
        return candidate
    return Path("hexis.json")


# ---------------------------------------------------------------------------
# Minimal stdlib YAML parser for Hexis manifest, bundle, library, and check files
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
    """Parse the subset of YAML used by Hexis manifests, bundles, library entries, and checks."""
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
# Reference, registry, library overlay, and layer loading (Schemas 3 & 4)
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
    if not path.is_file():
        raise HexisError(f"Hexis reference file not found: {path}")
    ref = json.loads(_read_bounded(path))
    schema = ref.get("schema")
    version = ref.get("version", "")
    profiles = ref.get("profiles", {})
    files = ref.get("files", {})
    if schema not in (3, 4) or not VERSION_RE.fullmatch(str(version)):
        raise HexisError(
            f"Unsupported Hexis schema {schema!r} or version {version!r} (supported schemas: 3, 4)"
        )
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
    if schema == 4:
        order = ref.get("profile_order")
        if not isinstance(order, dict):
            raise HexisError("Schema 4 reference missing required 'profile_order'")
        for profile, rules in profiles.items():
            keys = order.get(profile)
            if not isinstance(keys, list) or len(keys) != len(set(keys)) or set(keys) != set(rules.keys()):
                raise HexisError(f"Invalid or incomplete profile_order for {profile!r}")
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
    profile_order = ref.get("profile_order") if ref["schema"] == 4 else None

    for profile in profiles:
        if profile_order is not None:
            keys = list(profile_order[profile])
        else:
            keys = sorted(ref["profiles"][profile].keys())
            md = next(
                (content for p, content in files.items() if p.endswith(f"/{profile}/development-guidance.md")),
                None,
            )
            if md is not None:
                keys.sort(
                    key=lambda k: md.find(ref["profiles"][profile][k])
                    if ref["profiles"][profile][k] in md
                    else sys.maxsize
                )
        for k in keys:
            full_key = f"{profile}.{k}"
            value, source = rules[full_key]
            ordered_rules.append({"key": full_key, "short_key": k, "source": source, "text": value})

    user_ext_dir = user_config_path.parent if user_config_path else None
    project_ext_dir = project_dir / ".hexis"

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

    guidance_dirs = []
    if user_ext_dir is not None:
        guidance_dirs.append(user_ext_dir / "development-guidance.d")
    guidance_dirs.append(project_ext_dir / "development-guidance.d")
    local_guidance = [
        {"name": name, "text": _read_bounded(p).strip()}
        for name, p in _collect_dropins(guidance_dirs, (".md",))
    ]

    artifact_dirs = []
    if user_ext_dir is not None:
        artifact_dirs.append(user_ext_dir / "artifacts.d")
    artifact_dirs.append(project_ext_dir / "artifacts.d")
    local_artifacts = [
        {"name": name, "text": _read_bounded(p).strip()}
        for name, p in _collect_dropins(artifact_dirs, (".md", ".yml", ".yaml", ".txt"))
    ]

    bundle_artifacts: dict[str, dict[str, str]] = {}
    for profile in profiles:
        bundle = registry["bundles"].get(profile)
        if bundle is None:
            continue
        prefix = f"{bundle['rel_path']}/artifacts/"
        arts = {
            rel[len(prefix) :]: content
            for rel, content in sorted(files.items())
            if rel.startswith(prefix)
        }
        if arts:
            bundle_artifacts[profile] = arts

    return {
        "version": ref["version"],
        "profiles": profiles,
        "rules": ordered_rules,
        "local_guidance": local_guidance,
        "library": library_entries,
        "local_artifacts": local_artifacts,
        "_bundle_artifacts": bundle_artifacts,
    }


# ---------------------------------------------------------------------------
# Mandatory block parsing, link rebasing, rendering, and stats
# ---------------------------------------------------------------------------

def _strip_mandatory_prefix(line: str) -> str:
    s = line.strip()
    for prefix in ("* **`[Mandatory]`**", "- **`[Mandatory]`**", "**`[Mandatory]`**"):
        if s.startswith(prefix):
            return s[len(prefix) :].lstrip(": ").strip()
    return s.lstrip("*- ").strip()


def _utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def rebase_bundle_artifact_links(text: str, profile: str, context_rel_prefix: str | None) -> str:
    """Rewrite bundle-relative `artifacts/...` Markdown links to point at `<prefix>/bundles/<profile>/artifacts/...`."""
    if not context_rel_prefix:
        return text
    base = context_rel_prefix.rstrip("/")
    return ARTIFACT_LINK_RE.sub(
        lambda m: f"{m.group(1)}{base}/bundles/{profile}/{m.group(2)}{m.group(3)}",
        text,
    )


def extract_mandatory_blocks(
    text: str,
    prof: str,
    context_rel_prefix: str | None = None,
) -> list[str]:
    """Extract complete mandatory Markdown list blocks including indented continuations after blank lines.

    Supported authoring grammar:
    - A mandatory requirement is a list item (`*` or `-`) containing `` `[Mandatory]` `` outside fenced code blocks.
    - Subordinate lines (nested lists, numbered lists, continuation paragraphs) indented strictly further than
      the list marker are preserved, including across blank lines when the next non-blank line remains indented.
    - Stops at the next peer list item, heading, thematic break, or EOF.
    - Ignores the normativity legend bullet (`* **`[Mandatory]`**: Non-negotiable...`).
    """
    blocks: list[str] = []
    lines = text.splitlines()
    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue

        if "`[Mandatory]`" in line and not stripped.startswith("* **`[Mandatory]`**: Non-negotiable"):
            if not (stripped.startswith("*") or stripped.startswith("-")):
                i += 1
                continue
            base_indent = len(line) - len(line.lstrip(" "))
            block_lines = [f"- ({prof}) {_strip_mandatory_prefix(line)}"]
            j = i + 1
            sub_fence = False
            while j < len(lines):
                nxt = lines[j]
                nxt_stripped = nxt.strip()
                if not nxt_stripped:
                    if sub_fence:
                        block_lines.append("")
                        j += 1
                        continue
                    # Look ahead past blank lines: continue only if next non-blank line is indented > base_indent
                    k = j + 1
                    while k < len(lines) and not lines[k].strip():
                        k += 1
                    if k < len(lines):
                        la = lines[k]
                        la_indent = len(la) - len(la.lstrip(" "))
                        if la_indent > base_indent:
                            block_lines.append("")
                            j += 1
                            continue
                    break
                nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                if sub_fence:
                    block_lines.append(nxt)
                    if nxt_stripped.startswith("```"):
                        sub_fence = False
                    j += 1
                    continue
                if nxt_indent > base_indent:
                    if nxt_stripped.startswith("```"):
                        sub_fence = True
                    block_lines.append(nxt)
                    j += 1
                else:
                    break
            # Trim any trailing blank lines
            while block_lines and not block_lines[-1].strip():
                block_lines.pop()
            block_text = "\n".join(block_lines) + "\n"
            block_text = rebase_bundle_artifact_links(block_text, prof, context_rel_prefix)
            blocks.append(block_text)
            i = j
        else:
            i += 1
    return blocks


def render_markdown(
    doc: dict[str, Any],
    context_rel_prefix: str | None = None,
) -> str:
    """Render full comprehensive Markdown output."""
    out: list[str] = [f"## Hexis {doc['version']} · {', '.join(doc['profiles'])}\n\n"]
    for rule in doc["rules"]:
        prof = rule["key"].split(".", 1)[0]
        body = rebase_bundle_artifact_links(rule["text"], prof, context_rel_prefix)
        if rule["short_key"].startswith("doc-"):
            out.append(f"\n<!-- {rule['key']} ({rule['source']}) -->\n{body}\n")
        else:
            out.append(f"- **{rule['key']}** ({rule['source']}) — {body}\n")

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
            if entry.get("reference_example"):
                out.append(f"  - *Example*: {entry['reference_example']}\n")
            if entry.get("verification"):
                out.append(f"  - *Verification*: {entry['verification']}\n")
            if entry.get("exceptions"):
                out.append(f"  - *Exceptions*: {entry['exceptions']}\n")

    if doc["local_artifacts"]:
        out.append("\n### Local artifacts\n")
        for item in doc["local_artifacts"]:
            out.append(f"\n<!-- local:artifacts.d/{item['name']} -->\n{item['text']}\n")

    return "".join(out)


def build_context_files(doc: dict[str, Any]) -> dict[str, str]:
    """Build deterministic on-demand supplementary Markdown files for .hexis/context/."""
    ctx: dict[str, str] = {}

    by_profile: dict[str, list[dict[str, str]]] = {}
    for rule in doc["rules"]:
        prof = rule["key"].split(".", 1)[0]
        if rule["short_key"].startswith("doc-"):
            by_profile.setdefault(prof, []).append(rule)

    bundle_artifacts: dict[str, dict[str, str]] = doc.get("_bundle_artifacts") or {}
    for prof in doc["profiles"]:
        secs = by_profile.get(prof)
        if secs:
            parts = [f"<!-- Hexis {doc['version']} supplementary guidance: {prof} -->\n"]
            for r in secs:
                parts.append(f"\n<!-- {r['key']} ({r['source']}) -->\n{r['text']}\n")
            ctx[f"bundles/{prof}/development-guidance.md"] = "".join(parts)
        for art_name, art_content in sorted(bundle_artifacts.get(prof, {}).items()):
            ctx[f"bundles/{prof}/artifacts/{art_name}"] = art_content

    by_group: dict[str, list[dict[str, Any]]] = {}
    for entry in doc["library"]:
        group = entry["id"].split("/", 1)[0]
        by_group.setdefault(group, []).append(entry)

    for group in sorted(by_group):
        parts = [f"# Hexis Software Library — {group}\n\n"]
        for e in by_group[group]:
            parts.append(f"## {e['id']} ({e['source']}) — {e['capability']}\n\n")
            parts.append(f"- **Status**: {e['status']}\n")
            parts.append(f"- **Approved**: {e['approved_package_or_implementation']}\n")
            if e.get("reference_example"):
                parts.append(f"- **Example**: {e['reference_example']}\n")
            if e.get("rules"):
                parts.append("- **Rules**:\n")
                for r in e["rules"]:
                    parts.append(f"  - {r}\n")
            if e.get("verification"):
                parts.append(f"- **Verification**: {e['verification']}\n")
            if e.get("exceptions"):
                parts.append(f"- **Exceptions**: {e['exceptions']}\n")
            parts.append("\n")
        ctx[f"library/{group}.md"] = "".join(parts)

    for item in doc["local_artifacts"]:
        ctx[f"artifacts/{item['name']}"] = item["text"] + "\n"

    return ctx


def write_context_files(context_dir: Path, ctx_files: dict[str, str]) -> list[Path]:
    written: list[Path] = []
    for rel, content in sorted(ctx_files.items()):
        dest = context_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(dest)
    return written


def render_compact_markdown(
    doc: dict[str, Any],
    max_bytes: int = DEFAULT_COMPACT_BUDGET,
    context_rel_prefix: str = ".hexis/context",
) -> str:
    """Render compact, budget-enforced Markdown in strict priority order.

    Never silently truncates or drops mandatory requirements; raises HexisError
    with a per-section byte breakdown if mandatory content exceeds max_bytes.
    """
    prefix = context_rel_prefix.rstrip("/")
    header = f"## Hexis {doc['version']} (compact) · {', '.join(doc['profiles'])}\n\n"

    # 1. Project-specific overrides & local guidance
    sec1_lines: list[str] = []
    for rule in doc["rules"]:
        if rule["source"] in ("user", "project"):
            prof = rule["key"].split(".", 1)[0]
            body = rebase_bundle_artifact_links(rule["text"], prof, prefix)
            sec1_lines.append(f"- **{rule['key']}** ({rule['source']}) — {body}\n")
    for item in doc["local_guidance"]:
        sec1_lines.append(f"\n<!-- local:development-guidance.d/{item['name']} -->\n{item['text']}\n")
    sec1 = "### 1. Project overrides & local guidance\n\n" + "".join(sec1_lines) + "\n" if sec1_lines else ""

    # 2. Applicable mandatory engineering constraints (full semantic blocks)
    sec2_lines: list[str] = []
    for rule in doc["rules"]:
        if rule["source"] in ("user", "project"):
            continue
        if not rule["short_key"].startswith("doc-"):
            sec2_lines.append(f"- **{rule['key']}** — {rule['text']}\n")
        else:
            prof = rule["key"].split(".", 1)[0]
            sec2_lines.extend(extract_mandatory_blocks(rule["text"], prof, prefix))
    sec2 = "### 2. Mandatory engineering constraints\n\n" + "".join(sec2_lines) + "\n" if sec2_lines else ""

    # 3. Mandatory software capabilities (status == Mandatory ONLY)
    mandatory_libs = [
        e for e in doc["library"]
        if e.get("status", "").lower() == "mandatory"
    ]
    recommended_libs = sorted(
        [e for e in doc["library"] if e.get("status", "").lower() != "mandatory"],
        key=lambda e: (0 if e.get("source") == "project" else 1),
    )
    sec3_lines: list[str] = []
    for e in mandatory_libs:
        sec3_lines.append(
            f"- **{e['id']}** ({e['source']}) · {e['capability']} — {e['approved_package_or_implementation']}\n"
        )
        for r in e.get("rules", []) or []:
            sec3_lines.append(f"  - {r}\n")
        if e.get("exceptions") and e["exceptions"].strip().lower() != "none":
            sec3_lines.append(f"  - *Exceptions*: {e['exceptions']}\n")
    sec3 = "### 3. Mandatory software capabilities\n\n" + "".join(sec3_lines) + "\n" if sec3_lines else ""

    # 4. Verification requirements
    verif_seen: set[str] = set()
    sec4_lines: list[str] = []
    for e in mandatory_libs:
        v = e.get("verification", "").strip()
        if v and v not in verif_seen:
            verif_seen.add(v)
            sec4_lines.append(f"- ({e['id']}) {v}\n")
    for item in doc["local_artifacts"]:
        sec4_lines.append(f"- Local artifact `{item['name']}`: consult `{prefix}/artifacts/{item['name']}`\n")
    sec4 = "### 4. Verification requirements\n\n" + "".join(sec4_lines) + "\n" if sec4_lines else ""

    # 6. On-demand guidance index
    ctx_files = build_context_files(doc)
    sec6_lines: list[str] = [
        "Consult these local files on demand before working in the corresponding area:\n\n"
    ]
    for rel in sorted(ctx_files):
        if rel.startswith("bundles/") and rel.endswith("/development-guidance.md"):
            bundle = rel[len("bundles/") : -len("/development-guidance.md")]
            sec6_lines.append(
                f"- **{bundle} guidance** (architecture, rationale, non-mandatory practices): `{prefix}/{rel}`\n"
            )
        elif rel.startswith("library/"):
            group = rel[len("library/") : -3]
            count = sum(1 for e in doc["library"] if e["id"].startswith(f"{group}/"))
            sec6_lines.append(
                f"- **{group} library** ({count} capabilities with examples, rules & verification): `{prefix}/{rel}`\n"
            )
        elif rel.startswith("artifacts/"):
            name = rel[len("artifacts/") :]
            sec6_lines.append(f"- **local artifact `{name}`**: `{prefix}/{rel}`\n")
    sec6 = "### 6. On-demand guidance index\n\n" + "".join(sec6_lines)

    mandatory_total = _utf8_len(header + sec1 + sec2 + sec3 + sec4 + sec6)
    if mandatory_total > max_bytes:
        breakdown = (
            f"Compact budget exceeded: mandatory content requires {mandatory_total} UTF-8 bytes "
            f"(budget: {max_bytes} bytes).\n"
            f"  Header:                         {_utf8_len(header)} bytes\n"
            f"  1. Project overrides & local:   {_utf8_len(sec1)} bytes\n"
            f"  2. Mandatory constraints:       {_utf8_len(sec2)} bytes\n"
            f"  3. Mandatory capabilities:      {_utf8_len(sec3)} bytes\n"
            f"  4. Verification requirements:   {_utf8_len(sec4)} bytes\n"
            f"  6. On-demand guidance index:    {_utf8_len(sec6)} bytes\n"
            f"Increase --max-bytes or narrow active profiles/local overrides."
        )
        raise HexisError(breakdown)

    # 5. Recommended software capabilities (fit cleanly within remaining budget)
    sec5 = ""
    if recommended_libs:
        sec5_header = "### 5. Recommended software capabilities\n\n"
        sec5_lines: list[str] = []
        omitted = 0
        remaining = max_bytes - mandatory_total - _utf8_len(sec5_header) - 1
        footer_reserve = 96
        for e in recommended_libs:
            group = e["id"].split("/", 1)[0]
            src_tag = f" ({e['source']})" if e.get("source") != "reference" else ""
            line = (
                f"- **{e['id']}**{src_tag} · {e['capability']} ({e['status']}) — "
                f"{e['approved_package_or_implementation']} "
                f"(see `{prefix}/library/{group}.md`)\n"
            )
            line_bytes = _utf8_len(line)
            if line_bytes <= remaining - footer_reserve:
                sec5_lines.append(line)
                remaining -= line_bytes
            else:
                omitted += 1
        if omitted:
            sec5_lines.append(
                f"- *({omitted} additional recommendations available in `{prefix}/library/`)*\n"
            )
        if sec5_lines:
            sec5 = sec5_header + "".join(sec5_lines) + "\n"

    result = header + sec1 + sec2 + sec3 + sec4 + sec5 + sec6
    if _utf8_len(result) > max_bytes:
        raise HexisError(
            f"Rendered compact output ({_utf8_len(result)} bytes) exceeds budget ({max_bytes} bytes)"
        )
    return result


def compute_stats(doc: dict[str, Any], rendered: str, mode: str) -> dict[str, Any]:
    by_profile: dict[str, int] = {}
    for r in doc["rules"]:
        prof = r["key"].split(".", 1)[0]
        by_profile[prof] = by_profile.get(prof, 0) + _utf8_len(r["text"])

    by_library_group: dict[str, int] = {}
    for e in doc["library"]:
        group = e["id"].split("/", 1)[0]
        size = (
            _utf8_len(e["capability"])
            + _utf8_len(e["approved_package_or_implementation"])
            + sum(_utf8_len(x) for x in e.get("rules", []))
            + _utf8_len(e.get("reference_example", ""))
            + _utf8_len(e.get("verification", ""))
            + _utf8_len(e.get("exceptions", ""))
        )
        by_library_group[group] = by_library_group.get(group, 0) + size

    local_guidance_bytes = sum(_utf8_len(i["text"]) for i in doc["local_guidance"])
    local_artifacts_bytes = sum(_utf8_len(i["text"]) for i in doc["local_artifacts"])
    return {
        "mode": mode,
        "rendered_bytes": _utf8_len(rendered),
        "profiles": by_profile,
        "library_groups": dict(sorted(by_library_group.items())),
        "local_guidance_bytes": local_guidance_bytes,
        "local_artifacts_bytes": local_artifacts_bytes,
    }


def format_stats(stats: dict[str, Any]) -> str:
    lines = [
        f"Hexis stats ({stats['mode']} mode): {stats['rendered_bytes']} UTF-8 bytes total",
        "  Profiles (source text):",
    ]
    for k, v in stats["profiles"].items():
        lines.append(f"    - {k:26s} {v:7d} bytes")
    if stats["library_groups"]:
        lines.append("  Library groups (source text):")
        for k, v in stats["library_groups"].items():
            lines.append(f"    - {k:26s} {v:7d} bytes")
    lines.append(f"  Local guidance drop-ins:     {stats['local_guidance_bytes']:7d} bytes")
    lines.append(f"  Local artifacts drop-ins:    {stats['local_artifacts_bytes']:7d} bytes")
    return "\n".join(lines) + "\n"


def default_user_config() -> Path | None:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    candidate = base / "hexis" / "hexis.json"
    return candidate if candidate.exists() else None
