"""Build the data-only Hexis reference (Schema 3) from editable composable/ and library/ sources."""
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "implementations" / "python"))
from hexis_extract import parse_yaml  # noqa: E402

IDENT_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")


def build():
    ref = json.loads((root / "profiles.json").read_bytes())

    base = root / "composable"
    files = {}
    for path in sorted(base.rglob("*")):
        if path.is_symlink():
            raise ValueError(path)
        if path.is_file() and path.suffix in {".md", ".yml"}:
            files[path.relative_to(base).as_posix()] = path.read_text(encoding="utf-8")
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

    for path in sorted(base.glob("*/*/development-guidance.md")):
        name = path.parent.name
        rules = ref["profiles"].setdefault(name, {})
        sections = re.split(r"(?m)(?=^## )", path.read_text(encoding="utf-8"))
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
    return (json.dumps(ref, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


if __name__ == "__main__":
    data = build()
    if len(data) > 512 * 1024:
        raise ValueError(f"Release exceeds the 512 KiB offline reference limit ({len(data)} bytes)")
    (root / "hexis.json").write_bytes(data)
