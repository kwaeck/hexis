# Integrating Hexis with Claude Code

Claude Code automatically loads `CLAUDE.md` at the repository root (and modular rule files under `.claude/rules/*.md`).

## Option A — Dedicated Rule File (Recommended)

Writing Hexis output to `.claude/rules/hexis.md` keeps your hand-written `CLAUDE.md` clean while letting Claude Code load Hexis guidance automatically:

```bash
mkdir -p .claude/rules
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output .claude/rules/hexis.md
```

## Option B — Single `CLAUDE.md` File

If you prefer a single root file, either generate `CLAUDE.md` directly or import a generated file from your existing `CLAUDE.md`:

```bash
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output .hexis/compiled.md
```

Then add one line to your repository's `CLAUDE.md`:

```markdown
@.hexis/compiled.md
```

## Interactive Setup

Use the Hexis wizard to create `.hexis.json`, `.hexis/`, and `.claude/rules/hexis.md` automatically:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --project . \
  --target claude
```

## Refreshing After Changes

Whenever you update `.hexis.json`, `.hexis/library/`, or `.hexis/*.d/`, re-run `hexis_extract.py` (or `hexis-extract` in Rust) to regenerate `.claude/rules/hexis.md`.
