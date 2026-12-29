#!/usr/bin/env python3
"""Run the complete Hexis verification suite (reference check, Rust build/tests/clippy, Python acceptance tests)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = [
    ("Reference integrity & schema check", [sys.executable, "check.py"]),
    ("Rust build", ["cargo", "build", "--manifest-path", "implementations/rust/Cargo.toml"]),
    ("Rust unit tests", ["cargo", "test", "--manifest-path", "implementations/rust/Cargo.toml"]),
    ("Rust clippy", ["cargo", "clippy", "--manifest-path", "implementations/rust/Cargo.toml", "--all-targets", "--", "-D", "warnings"]),
    ("Python acceptance & parity suite", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
]

for label, cmd in STEPS:
    print(f"=== {label} ===")
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

print("\nAll Hexis verification checks passed.")
