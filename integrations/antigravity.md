# Integrating Hexis with Antigravity

Antigravity automatically discovers project rules in `.agents/rules/*.md`, `AGENTS.md`, and `GEMINI.md` at the repository root (as well as global rules under `~/.gemini/config/`).

## Option A — Workspace Rule File (Recommended)

Writing the compiled Hexis output to `.agents/rules/hexis.md` keeps it isolated from any other workspace rules and makes it easy to commit and share with your team:

```bash
mkdir -p .agents/rules
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output .agents/rules/hexis.md
```

To ensure Antigravity always loads the compiled Hexis rules unconditionally, you can prepend a rule header (or let `hexis_init.py --target antigravity` add it for you):

```markdown
---
trigger: always_on
---
```

## Option B — Shared `AGENTS.md`

If your team uses both Codex and Antigravity, generate a single `AGENTS.md` at the repository root — both tools discover it automatically:

```bash
python3 /path/to/hexis/implementations/python/hexis_extract.py \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config \
  --output AGENTS.md
```

## Interactive Setup

Use the Hexis wizard to choose your stack and generate `.hexis.json`, `.hexis/`, and `.agents/rules/hexis.md`:

```bash
python3 /path/to/hexis/implementations/python/hexis_init.py \
  --project . \
  --target antigravity
```

## Personal Defaults Across All Workspaces

Store personal defaults in `~/.config/hexis/hexis.json` (and optional `~/.config/hexis/*.d/` drop-ins). Omit `--no-user-config` when extracting so personal defaults merge underneath project `.hexis.json` overrides.
