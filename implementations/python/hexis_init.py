#!/usr/bin/env python3
"""Compatibility wrapper for hexis.init / `hexis init` / `hexis regenerate` / `hexis check`."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hexis.cli import main as _cli_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check" in args:
        cleaned = [a for a in args if a not in ("--check", "--regenerate")]
        return _cli_main(["check", *cleaned])
    if "--regenerate" in args:
        cleaned = [a for a in args if a != "--regenerate"]
        return _cli_main(["regenerate", *cleaned])
    return _cli_main(["init", *args])


if __name__ == "__main__":
    raise SystemExit(main())
