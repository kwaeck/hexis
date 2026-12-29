"""Build the data-only Hexis reference (Schema 4) from editable composable/, library/, and checks/ sources."""
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "src"))
from hexis.core import parse_yaml  # noqa: E402

IDENT_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
SCOPED_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}/[a-zA-Z0-9_-]{1,80}$")
VALID_SEVERITIES = {"error", "warning", "info"}
VALID_CHECK_KINDS = {"regex", "file_forbid", "manifest_forbid"}
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def validate_mandatory_grammar(path: Path, text: str) -> None:
    """Reject ambiguous `[Mandatory]` markers outside list items, legends, or fenced code blocks."""
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or "`[Mandatory]`" not in line:
            continue
        # Allowed: list item (`*` or `-`) or prose intro listing all 4 normativity levels
        if stripped.startswith("*") or stripped.startswith("-"):
            continue
        if "`[Recommended]`" in line and "`[Investigate]`" in line:
            continue
        raise ValueError(
            f"Ambiguous `[Mandatory]` marker in {path}:{lineno} (must be a list item): {stripped!r}"
        )


def validate_checks(
    checks: list[dict],
    valid_rules: set[str],
    valid_libs: set[str],
    valid_profiles: set[str],
) -> list[dict]:
    seen_ids: set[str] = set()
    validated: list[dict] = []
    lib_groups = {lib_id.split("/", 1)[0] for lib_id in valid_libs}
    for chk in checks:
        cid = str(chk.get("id", "")).strip()
        if not SCOPED_ID_RE.fullmatch(cid):
            raise ValueError(f"Invalid check id: {cid!r}")
        if cid in seen_ids:
            raise ValueError(f"Duplicate check id: {cid!r}")
        seen_ids.add(cid)

        severity = str(chk.get("severity", "")).strip()
        if severity not in VALID_SEVERITIES:
            raise ValueError(f"Invalid severity {severity!r} in check {cid!r}")

        kind = str(chk.get("kind", "")).strip()
        if kind not in VALID_CHECK_KINDS:
            raise ValueError(f"Invalid check kind {kind!r} in check {cid!r}")

        profiles = chk.get("profiles") or []
        if not isinstance(profiles, list) or not profiles:
            raise ValueError(f"Check {cid!r} must declare at least one profile")
        for p in profiles:
            if p not in valid_profiles and p not in valid_libs and p not in lib_groups:
                raise ValueError(f"Check {cid!r} references unknown profile/library {p!r}")

        hexis_rule = str(chk.get("hexis_rule", "")).strip()
        if not hexis_rule or (hexis_rule not in valid_rules and hexis_rule not in valid_libs):
            raise ValueError(f"Check {cid!r} references unknown hexis_rule {hexis_rule!r}")

        if kind == "regex":
            pattern = str(chk.get("pattern", ""))
            if not pattern:
                raise ValueError(f"Regex check {cid!r} missing pattern")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"Invalid regex in check {cid!r}: {exc}") from exc
        elif kind == "file_forbid":
            if not (chk.get("globs") or []):
                raise ValueError(f"file_forbid check {cid!r} missing globs")
        elif kind == "manifest_forbid":
            if not (chk.get("packages") or []):
                raise ValueError(f"manifest_forbid check {cid!r} missing packages")

        if not str(chk.get("message", "")).strip():
            raise ValueError(f"Check {cid!r} missing message")

        validated.append(chk)
    validated.sort(key=lambda c: c["id"])
    return validated


def build():
    ref = json.loads((root / "profiles.json").read_bytes())

    base = root / "composable"
    files = {}
    for path in sorted(base.rglob("*")):
        if path.is_symlink():
            raise ValueError(path)
        if path.is_file() and path.suffix in {".md", ".yml"}:
            rel = path.relative_to(base).as_posix()
            # Schema 4: omit duplicated development-guidance.md from files (stored once in profiles + profile_order)
            if rel.endswith("/development-guidance.md"):
                continue
            files[rel] = path.read_text(encoding="utf-8")
    ref["files"] = files

    lib_base = root / "library"
    library = {}
    for path in sorted(lib_base.rglob("*.yml")):
        if path.is_symlink():
            raise ValueError(path)
        rel = path.relative_to(lib_base)
        if len(rel.parts) != 2:
            raise ValueError(f"Expected library/<group>/<slug>.yml, got {rel}")
        group, slug = rel.parts[0], rel.stem
        if not IDENT_RE.fullmatch(group) or not IDENT_RE.fullmatch(slug):
            raise ValueError(f"Invalid library path {rel}")
        entry_id = f"{group}/{slug}"
        parsed = parse_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError(f"Expected YAML mapping in {path}")
        if parsed.get("id") and parsed["id"] != entry_id:
            raise ValueError(f"Mismatched id {parsed['id']!r} in {path} (expected {entry_id!r})")
        parsed["id"] = entry_id
        for req_field in ("capability", "approved_package_or_implementation"):
            if not str(parsed.get(req_field, "")).strip():
                raise ValueError(f"Missing {req_field} in {path}")
        library[entry_id] = parsed
    ref["library"] = library

    # Preserve initial short rule keys per profile before appending doc-* sections
    short_keys_by_profile = {p: sorted(m.keys()) for p, m in ref["profiles"].items()}
    profile_order: dict[str, list[str]] = {}

    for path in sorted(base.glob("*/*/development-guidance.md")):
        name = path.parent.name
        text = path.read_text(encoding="utf-8")
        validate_mandatory_grammar(path, text)
        # Validate bundle-local artifact links exist
        for link in LINK_RE.findall(text):
            if link.startswith(("http://", "https://", "#")):
                continue
            target = (path.parent / link.split("#", 1)[0]).resolve()
            if not target.is_file():
                raise ValueError(f"Broken link {link!r} in {path}")

        rules = ref["profiles"].setdefault(name, {})
        doc_keys: list[str] = []
        sections = re.split(r"(?m)(?=^## )", text)
        for section in sections:
            if not section.strip():
                continue
            title = section.splitlines()[0].lower()
            key = re.sub(r"[^a-z0-9]+", "-", title).strip("-")
            key = re.sub(r"^[0-9]+-", "", key)[:76]
            if name == "vue3" and key == "service-boundary":
                key = "services"
            else:
                key = "doc-" + key
                if key in rules:
                    raise ValueError((path, key))
            rules[key] = section.strip()
            if key not in doc_keys:
                doc_keys.append(key)

        trailing_short = [k for k in short_keys_by_profile.get(name, []) if k not in doc_keys]
        profile_order[name] = doc_keys + trailing_short

    for p, m in ref["profiles"].items():
        if p not in profile_order:
            profile_order[p] = sorted(m.keys())
        if len(profile_order[p]) != len(set(profile_order[p])) or set(profile_order[p]) != set(m.keys()):
            raise ValueError(f"Inconsistent profile_order for {p}")

    ref["profile_order"] = profile_order

    checks_base = root / "checks"
    raw_checks = []
    if checks_base.is_dir():
        for path in sorted(checks_base.glob("*.yml")):
            if path.is_symlink():
                raise ValueError(path)
            parsed = parse_yaml(path.read_text(encoding="utf-8"))
            for chk in (parsed.get("checks") or []):
                raw_checks.append(chk)

    valid_rules = {f"{p}.{k}" for p, m in ref["profiles"].items() for k in m}
    valid_libs = set(library.keys())
    valid_profiles = set(ref["profiles"].keys())
    ref["checks"] = validate_checks(raw_checks, valid_rules, valid_libs, valid_profiles)

    return (json.dumps(ref, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


if __name__ == "__main__":
    data = build()
    if len(data) > 512 * 1024:
        raise ValueError(f"Release exceeds the 512 KiB offline reference limit ({len(data)} bytes)")
    (root / "hexis.json").write_bytes(data)
    pkg_data = root / "src" / "hexis" / "data" / "hexis.json"
    pkg_data.parent.mkdir(parents=True, exist_ok=True)
    pkg_data.write_bytes(data)
