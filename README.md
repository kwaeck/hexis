# Hexis

A shared space of capabilities for AI engineering.

A versioned, data-only engineering reference packaged as plain JSON. Keep organisation and product requirements in their own repositories.

![Hexis CLI demo: auto-detect stack, compile agent rules, scan for security issues, and emit a CycloneDX SBOM](docs/demo.gif)

## Quick start

Follow the [5-minute hands-on walkthrough](QUICKSTART.md) (Hello World i18n API → customize library & drop-ins → extract LLM instructions → security scan & CycloneDX SBOM), or run the unified `hexis` CLI directly.

> [!NOTE]
> The PyPI package named `hexis` is an unrelated third-party project. Never run bare `uvx hexis` or `pip install hexis`. Install from a local wheel, a pinned Git tag, or a source checkout using the provisional distribution name `kwaeck-hexis`:

```bash
# From a locally built wheel (works in any directory, offline)
uv build --out-dir dist
uvx --from "$(pwd)/dist/kwaeck_hexis-0.4.0-py3-none-any.whl" hexis init --project /path/to/your-repo

# From a pinned Git release (once tag v0.4.0 is published)
uvx --from git+https://github.com/kwaeck/hexis@v0.4.0 hexis init --project /path/to/your-repo

# From a local source checkout (zero dependencies, Python 3.11+)
python3 implementations/python/hexis_init.py --project /path/to/your-repo
```

### CLI commands (`hexis`)

| Command | Purpose |
| :--- | :--- |
| `hexis init` | Offline stack detection, preview (`--dry-run`), and safe project initialisation |
| `hexis regenerate` | Recompile managed agent files & `.hexis/context/` from existing `.hexis.json` |
| `hexis check` | Read-only drift check on managed blocks and context manifest |
| `hexis extract` | Programmatic extraction (`--mode full\|compact`, `--max-bytes`, `--stats`, `--format json`) |
| `hexis scan` | Stack-aware static security checks (`text`, `json`, `sarif`, `--strict`, `--run-auditors`) |
| `hexis review` | Local grounded security review brief (no LLM call) |
| `hexis sbom` | CycloneDX 1.5 SBOM (Cargo, uv, requirements, npm, pnpm, Yarn v1/Berry, Bun) with explicit coverage |
| `hexis verify` | Run `hexis check` and `hexis scan` together for project CI |

**Agent integration guides**: [Claude Code](integrations/claude.md) · [Codex](integrations/codex.md) · [Antigravity](integrations/antigravity.md) · [Security & SBOM](integrations/security-scanning.md) · [Overview](integrations/README.md)

## Browse the engineering library

The [bundle registry](composable/README.md) contains technology-focused **best practices** (`development-guidance.md` and `artifacts/`) across foundations, languages, frameworks, and add-ons. Approved packages and services live separately in the [software library](library/README.md) (`library/<group>/<slug>.yml`) so you can adopt best practices without implicitly endorsing specific packages. The [manifest](composable/manifest.yml) defines dependency and conflict rules and nine starting stacks.

Use bundle IDs directly in the profile list. Selecting `fastapi` includes Python and engineering foundations. Selecting both Django and FastAPI reports the conflict for review. The `general` profile includes engineering foundations. Add `local-first` for offline behaviour. Rules and solution recommendations only enter the compiled reference through selected profiles or their dependencies.

## Choose the rules

Consuming tools can embed a copy of `hexis.json` or load a pinned release. Projects opt into layered configuration by adding `.hexis.json` at the root of their repository or context directory.

1. Start from an embedded release or an explicitly installed version.
2. Optionally set user-level defaults in your tool's platform configuration directory (for example, `~/.config/hexis/hexis.json` on Linux).
3. Copy `examples/local-first-app.json` (minimal) or `examples/project/.hexis.json` (full example with software library and drop-ins) to the project's `.hexis.json` and adapt it. A file containing just `{}` opts into the defaults. Project values take precedence over user defaults. The profile and library lists replace earlier lists. Rules replace individual keys. User rules for inactive profiles are skipped.
4. Add any local drop-in extensions under `.hexis/` (see below). Reload the project and inspect the compiled context before generating [LEAP](https://github.com/safitudo/leap) specifications or running builds.

Example for a Rust project

```json
{
  "version": "0.4.0",
  "profiles": ["general", "rust"],
  "library": [
    "rust/*",
    "!rust/embedded-relational-persistence",
    "common/postgres",
    "local/*"
  ],
  "rules": { "rust.testing": "Run cargo test --locked --workspace before review." }
}
```

Profile, library and rule names use letters, digits, underscores and hyphens. Unknown project keys, empty rule text, missing library IDs and missing pinned releases block new LEAP generation and builds. Review local overrides as carefully as any other agent instructions. Do not put secrets in them.

## Local expandability and software library

Practices (`composable/`) and approved software/packages (`library/`) are kept separate and are both locally expandable without modifying upstream `hexis.json`. Place local overlays and drop-in files under `.hexis/` at the project root (and optionally under `~/.config/hexis/` for personal defaults):

```text
.hexis.json                          # Profile selection, version pin, library selectors, single-key overrides
.hexis/
├── library/                         # Software library overlay (<group>/<slug>.yml)
│   ├── rust/                        # Same path overrides upstream library/rust/*.yml
│   └── local/                       # Org/internal-only solutions & services
├── development-guidance.d/          # *.md drop-ins appended in lexical order (e.g. 10-security.md)
└── artifacts.d/                     # Local checklists, templates, or bundle artifact extensions
```

- **Unified software library (`library/` + `.hexis/library/`)**: Upstream entries live in `library/<group>/<slug>.yml` (e.g. `library/rust/http-client-networking.yml`, `library/common/postgres.yml`). Select what your project allows in `.hexis.json` using exact IDs (`"common/postgres"`), group wildcards (`"rust/*"`, `"local/*"`), and exclusions (`"!rust/embedded-relational-persistence"`). Dropping a file at the same relative path under `.hexis/library/` automatically overrides the upstream entry, and `.hexis/library/local/*.yml` holds internal-only solutions. See [examples/project/](examples/project/.hexis.json) for a working example.
- **Deterministic precedence (lowest → highest)**:
  1. Upstream `hexis.json` reference (selected `profiles` + transitive `requires` in manifest layer order, plus `library/` pool)
  2. User defaults (`~/.config/hexis/hexis.json`, `~/.config/hexis/library/`, and `~/.config/hexis/*.d/`)
  3. Project `.hexis.json` (`profiles` and `library` selectors replace earlier lists; `rules` overrides individual keys)
  4. Project `.hexis/library/` overlays (exact path shadows upstream/user) and `.hexis/*.d/` drop-ins sorted lexicographically (`00-`..`99-`).

## Extract LLM instructions

Standalone reference extractors compile `hexis.json`, `.hexis.json`, enabled `library/` entries, and `.hexis/*.d/` drop-ins into deterministic Markdown (or JSON) instructions:

- **`--mode full`** (default for `hexis_extract.py` / `hexis-extract`): emits the complete engineering guidance, library specs, and local drop-ins — ideal for consumers that manage context explicitly across bounded experiments.
- **`--mode compact`** (default for `hexis_init.py`, default `--max-bytes 24576`): emits a concise, budget-enforced contract containing all mandatory rules, project overrides, and an index to on-demand supplementary files written under `.hexis/context/`. Never silently truncates; fails explicitly if mandatory content exceeds `--max-bytes`. Pass `--stats` to inspect per-profile and library-group byte sizes.
- **Safe initialization & regeneration**: `hexis_init.py` preserves handwritten content in existing `AGENTS.md`, `.claude/rules/hexis.md`, and `.agents/rules/hexis.md` using `<!-- HEXIS:START -->` / `<!-- HEXIS:END -->` managed blocks, supports `--dry-run`, and provides `--regenerate` to recompile from existing `.hexis.json` without resetting it.

- **Python** (stdlib-only, zero dependencies): [implementations/python/](implementations/python/README.md)
  ```bash
  python3 implementations/python/hexis_extract.py --reference hexis.json --project examples/project --no-user-config --mode compact --stats
  ```
- **Rust** (minimal standalone crate): [implementations/rust/](implementations/rust/README.md)
  ```bash
  cargo run --manifest-path implementations/rust/Cargo.toml -- --reference hexis.json --project examples/project --no-user-config --mode compact --stats
  ```

Both implementations produce identical Markdown and JSON output.

## Maintain and verify the reference

Edit the Markdown, YAML and examples under `composable/`, the software library entries under `library/`, the security checks under `checks/`, and the short rules in `profiles.json`. Run `python3 pack.py` to rebuild `hexis.json`, then run the full verification suite:

```bash
python3 verify.py
```

`verify.py` checks reference integrity and cross-references (`check.py`), builds and tests the Rust extractor (`cargo test` + `cargo clippy`), and runs the Python acceptance and parity suite (`tests/test_hexis.py`).

A document section has a stable override key while its heading remains unchanged. Check generated keys when renaming headings. Version changes must be reflected in `profiles.json`, `pyproject.toml`, `src/hexis/__init__.py`, `composable/manifest.yml`, `implementations/rust/Cargo.toml`, and the example pins. Schema 4 stores each compiled guidance section once (ordered by `profile_order`) alongside `files`, `library`, and `checks`; both Python and Rust extractors also retain a Schema 3 reader for `0.3.x` references.

## Publish and consume updates

Maintain a public GitHub repository with a `main` branch. Change the numeric `x.y.z` version for every release, including formatting changes. Commit the reference and tag the same revision. Keep `hexis.json` below 512 KiB. To check an embedded copy in a downstream repository for drift, run `python3 check.py /path/to/embedded/hexis.json`.

Consumers can fetch `main/hexis.json` over HTTPS, verify the previewed content with its SHA-256 digest, and cache installed versions locally. Pin a specific `version` in user or project configuration (an explicit project pin takes precedence) to keep builds reproducible or restore an earlier release. Keep copies of older releases when upgrading an embedded reference.

## License

Dual-licensed under either of:

- [MIT License](LICENSE-MIT)
- [Apache License, Version 2.0](LICENSE-APACHE)

at your option.
