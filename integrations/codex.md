# Integrating Hexis with Codex

Codex automatically reads `AGENTS.md` from the repository root (walking up from the working directory) and defaults to a combined project instruction budget of 32 KiB.

## Initialise a Managed `AGENTS.md` (Recommended)

Use `hexis_init.py` to generate `.hexis.json`, `.hexis/context/` (on-demand guidance), and a compact (≤ 24 KiB) managed block inside `AGENTS.md`:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --preset python-fastapi-service \
  --target codex
```

Any handwritten content already in `AGENTS.md` outside `<!-- HEXIS:START --> ... <!-- HEXIS:END -->` is preserved automatically.

## Regenerate After Config or Drop-In Changes

Keep project-specific notes either outside the managed block in `AGENTS.md` or in `.hexis/development-guidance.d/*.md`. Recompile without resetting `.hexis.json`:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --regenerate \
  --target codex
```

## CI Drift Check

Verify that the managed block in `AGENTS.md` and `.hexis/context/` match `.hexis.json` (ignoring handwritten content outside the managed block):

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --check \
  --target codex
```

## Programmatic Full Extraction

For bounded experiment runners that manage context explicitly without the 32 KiB limit, invoke `hexis_extract.py` (Python) or `hexis-extract` (Rust) directly with `--mode full`:

```bash
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --mode full
```
