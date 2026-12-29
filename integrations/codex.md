# Integrating Hexis with Codex

Codex automatically reads `AGENTS.md` from the repository root (walking up from the working directory).

## Generate `AGENTS.md`

From your project root:

```bash
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output AGENTS.md
```

Using the Rust binary instead:

```bash
hexis-extract \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output AGENTS.md
```

## Combining with Hand-Written Project Notes

Keep project-specific Codex notes in `.hexis/development-guidance.d/90-codex-notes.md` instead of editing the generated `AGENTS.md` directly. Every time you regenerate `AGENTS.md`, your local drop-ins are appended in deterministic lexical order.

## Interactive Setup

Use the Hexis wizard to pick your stack and generate `.hexis.json`, `.hexis/`, and `AGENTS.md` in one step:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --project . \
  --target codex
```

## Optional CI Drift Check

```bash
diff -u AGENTS.md <(python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config)
```
