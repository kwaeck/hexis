"""Verify Hexis reference integrity, schema consistency, cross-references, and examples."""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
raw = (root / "hexis.json").read_bytes()
from pack import build, validate_checks  # noqa: E402

sys.path.insert(0, str(root / "src"))
from hexis import __version__ as pkg_version  # noqa: E402
from hexis import core as hx  # noqa: E402

assert raw == build(), "Run python3 pack.py to refresh hexis.json"
pkg_ref = root / "src" / "hexis" / "data" / "hexis.json"
assert pkg_ref.is_file() and pkg_ref.read_bytes() == raw, "Run python3 pack.py to sync src/hexis/data/hexis.json"

ref = json.loads(raw)
assert len(raw) <= 512 * 1024 and ref["schema"] == 4
assert ref["version"] == pkg_version, f"Version mismatch: hexis.json={ref['version']} vs package={pkg_version}"
assert re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", ref["version"])
assert "general" in ref["profiles"]

# Verify no duplicated development-guidance.md in files and complete profile_order
assert not any(k.endswith("/development-guidance.md") for k in ref["files"]), "Schema 4 must not duplicate development-guidance.md in files"
for profile, rules in ref["profiles"].items():
    assert rules and all(value.strip() for value in rules.values())
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", k) for k in [profile, *rules])
    order = ref["profile_order"][profile]
    assert len(order) == len(set(order)) and set(order) == set(rules.keys()), profile

assert ref.get("library"), "Expected non-empty library catalogue"
for lib_id, entry in ref["library"].items():
    assert re.fullmatch(r"[a-zA-Z0-9_-]{1,80}/[a-zA-Z0-9_-]{1,80}", lib_id), lib_id
    assert entry["id"] == lib_id and entry.get("capability", "").strip(), lib_id

valid_rules = {f"{p}.{k}" for p, m in ref["profiles"].items() for k in m}
valid_libs = set(ref["library"].keys())
valid_profiles = set(ref["profiles"].keys())
assert ref.get("checks"), "Expected packaged security checks in hexis.json"
validate_checks(ref["checks"], valid_rules, valid_libs, valid_profiles)

registry = hx.load_registry(ref)
for preset in registry["manifest"].get("presets", []):
    resolved = hx._resolve_bundles(
        registry,
        ["general"] + [b for b in preset["bundles"] if b != "engineering-foundations"],
    )
    assert resolved, preset["id"]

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

print(
    f"Verified Hexis {ref['version']} "
    f"(schema {ref['schema']}, {len(raw)} bytes, "
    f"{len(ref['library'])} library entries, {len(ref['checks'])} checks)"
)
