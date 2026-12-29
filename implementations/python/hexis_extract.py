#!/usr/bin/env python3
"""Compatibility wrapper for hexis.core / `hexis extract`."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hexis.cli import main as _cli_main  # noqa: E402
from hexis.core import *  # noqa: E402, F401, F403
from hexis.core import (  # noqa: E402, F401
    _resolve_bundles,
    _strip_mandatory_prefix,
    extract_mandatory_blocks as _extract_mandatory_blocks,
)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return _cli_main(["extract", *args])


if __name__ == "__main__":
    raise SystemExit(main())
