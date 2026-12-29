# Integrating Hexis with Claude Code

Claude Code automatically loads `CLAUDE.md` at the repository root and modular rule files under `.claude/rules/*.md`.

## Option A — Managed `.claude/rules/hexis.md` (Recommended)

Use `hexis_init.py` to create `.hexis.json`, `.hexis/context/`, and a compact (≤ 24 KiB) managed block in `.claude/rules/hexis.md` without overwriting your hand-written `CLAUDE.md`:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --preset python-fastapi-service \
  --target claude
```

Regenerate after editing `.hexis.json`, `.hexis/library/`, or `.hexis/*.d/` (preserving any handwritten notes outside the managed markers):

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --regenerate \
  --target claude
```

Check for drift in CI:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --check \
  --target claude
```

## Option B — Importing a Standalone Compiled File from `CLAUDE.md`

If you prefer referencing a full compiled file from `CLAUDE.md`, extract to `.hexis/compiled.md`:

```bash
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --mode compact \
  --context-dir .hexis/context \
  --output .hexis/compiled.md
```

Then add one line to your repository's `CLAUDE.md`:

```markdown
@.hexis/compiled.md
```
