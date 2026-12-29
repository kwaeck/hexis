"""Check examples and optionally compare against an embedded hexis.json copy."""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
raw = (root / "hexis.json").read_bytes()
from pack import build

assert raw == build(), "Run python3 pack.py to refresh hexis.json"
ref = json.loads(raw)
assert len(raw) <= 512 * 1024 and ref["schema"] == 3
assert re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", ref["version"])
assert "general" in ref["profiles"]
for profile, rules in ref["profiles"].items():
    assert rules and all(value.strip() for value in rules.values())
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", k) for k in [profile, *rules])

assert ref.get("library"), "Expected non-empty library catalogue in Schema 3"
for lib_id, entry in ref["library"].items():
    assert re.fullmatch(r"[a-zA-Z0-9_-]{1,80}/[a-zA-Z0-9_-]{1,80}", lib_id), lib_id
    assert entry["id"] == lib_id and entry.get("capability", "").strip(), lib_id

LIB_SELECTOR_RE = re.compile(r"^!?[a-zA-Z0-9_-]{1,80}/(\*|[a-zA-Z0-9_-]{1,80})$")

example_paths = list((root / "examples").glob("*.json"))
project_example = root / "examples/project/.hexis.json"
if project_example.exists():
    example_paths.append(project_example)
for path in example_paths:
    example = json.loads(path.read_bytes())
    assert example["version"] == ref["version"], path
    keys = {f"{p}.{k}" for p in example["profiles"] for k in ref["profiles"][p]}
    assert example.get("rules", {}).keys() <= keys, path
    for selector in example.get("library", []):
        assert LIB_SELECTOR_RE.fullmatch(selector), (path, selector)

if len(sys.argv) > 1:
    target = Path(sys.argv[1])
    asset = target / "hexis.json" if target.is_dir() else target
    assert asset.read_bytes() == raw, "Embedded reference differs"
print(f"Verified Hexis {ref['version']} (schema {ref['schema']}, {len(raw)} bytes, {len(ref['library'])} library entries)")
