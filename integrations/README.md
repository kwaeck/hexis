# Agent Integrations

Hexis compiles your selected stack, approved software library, and `.hexis/*.d/` drop-ins into a single deterministic Markdown file that any AI coding agent can read.

| Agent | Recommended Target File | Guide |
| :--- | :--- | :--- |
| **Claude Code** | `CLAUDE.md` (or `.claude/rules/hexis.md`) | [Claude Code integration](claude.md) |
| **OpenAI Codex** | `AGENTS.md` | [Codex integration](codex.md) |
| **Google Antigravity** | `.agents/rules/hexis.md` (or `AGENTS.md` / `GEMINI.md`) | [Antigravity integration](antigravity.md) |
| **Security & SBOM** | `hexis-scan.sarif`, `sbom.cdx.json`, LLM review brief | [Security scanning & SBOM](security-scanning.md) |

## Quickest Setup (Interactive Wizard)

Run the zero-dependency wizard to pick your stack and generate `.hexis.json`, the `.hexis/` drop-in folders, and your agent instruction file in one step:

```bash
python3 implementations/python/hexis_init.py --project /path/to/your-repo
```

Or non-interactively with a starter preset:

```bash
python3 implementations/python/hexis_init.py \
  --project /path/to/your-repo \
  --preset fastapi-vue3-fullstack \
  --target all
```

## Keeping Generated Instructions Fresh

Keep `.hexis.json` and `.hexis/` as the source of truth in version control. Re-run the extractor whenever you change profiles, rules, or drop-ins (or add a CI check comparing the generated file to the committed copy).
