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
assert len(raw) <= 512 * 1024 and ref["schema"] == 2
assert re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", ref["version"])
assert "general" in ref["profiles"]
for profile, rules in ref["profiles"].items():
    assert rules and all(value.strip() for value in rules.values())
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", k) for k in [profile, *rules])
for path in (root / "examples").glob("*.json"):
    example = json.loads(path.read_bytes())
    assert example["version"] == ref["version"], path
    keys = {f"{p}.{k}" for p in example["profiles"] for k in ref["profiles"][p]}
    assert example.get("rules", {}).keys() <= keys, path
if len(sys.argv) > 1:
    target = Path(sys.argv[1])
    asset = target / "hexis.json" if target.is_dir() else target
    assert asset.read_bytes() == raw, "Embedded reference differs"
print("Verified Hexis", ref["version"])
