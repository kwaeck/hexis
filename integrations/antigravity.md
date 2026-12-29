# Integrating Hexis with Antigravity

Antigravity automatically discovers project rules in `.agents/rules/*.md`, `AGENTS.md`, and `GEMINI.md` at the repository root (as well as global rules under `~/.gemini/config/`).

## Option A — Managed `.agents/rules/hexis.md` (Recommended)

Use `hexis_init.py` to generate `.hexis.json`, `.hexis/context/`, and `.agents/rules/hexis.md` (including `trigger: always_on` frontmatter and a compact ≤ 24 KiB managed block):

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --preset python-fastapi-service \
  --target antigravity
```

Regenerate after editing `.hexis.json`, `.hexis/library/`, or `.hexis/*.d/` (preserving any handwritten notes outside `<!-- HEXIS:START --> ... <!-- HEXIS:END -->`):

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --regenerate \
  --target antigravity
```

Check for drift in CI:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --check \
  --target antigravity
```

## Option B — Shared `AGENTS.md`

If your team uses both Codex and Antigravity, initialise with `--target codex` to maintain a single managed `AGENTS.md` at the repository root — both tools discover it automatically.

## Personal Defaults Across All Workspaces

Store personal defaults in `~/.config/hexis/hexis.json` (and optional `~/.config/hexis/library/` or `~/.config/hexis/*.d/` drop-ins). Omit `--no-user-config` when invoking `hexis_extract.py` so personal defaults merge underneath project `.hexis.json` overrides.
