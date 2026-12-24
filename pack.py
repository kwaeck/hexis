"""Build Ichor's data-only reference from the editable Hexis sources."""
import json
from pathlib import Path
import re

root = Path(__file__).resolve().parent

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
        raise ValueError("Release exceeds the offline reference limit")
    (root / "hexis.json").write_bytes(data)
