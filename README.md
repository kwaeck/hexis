# Hexis

A shared space of capabilities for AI engineering.

A versioned, data-only engineering reference packaged as plain JSON. Keep organisation and product requirements in their own repositories.

## Quick start

Follow the [5-minute hands-on walkthrough](QUICKSTART.md) (Hello World i18n API → customize library & drop-ins → extract LLM instructions → security scan & CycloneDX SBOM), or jump straight into the zero-dependency wizard:

```bash
python3 implementations/python/hexis_init.py --project /path/to/your-repo
```

Or initialize non-interactively from a preset (use `--list` to see all presets and bundles):

```bash
python3 implementations/python/hexis_init.py \
  --project /path/to/your-repo \
  --preset fastapi-vue3-fullstack \
  --target all
```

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
  "version": "0.3.0",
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

Standalone reference extractors compile `hexis.json`, `.hexis.json`, enabled `library-available/` entries, and `.hexis/*.d/` drop-ins into a single deterministic Markdown (or JSON) instruction document ready for an LLM or agent:

- **Python** (stdlib-only, zero dependencies): [implementations/python/](implementations/python/README.md)
  ```bash
  python3 implementations/python/hexis_extract.py --reference hexis.json --project examples/project --no-user-config
  ```
- **Rust** (minimal standalone crate): [implementations/rust/](implementations/rust/README.md)
  ```bash
  cargo run --manifest-path implementations/rust/Cargo.toml -- --reference hexis.json --project examples/project --no-user-config
  ```

Both implementations produce identical Markdown and JSON output.

## Maintain the reference

Edit the Markdown, YAML and examples under `composable/`, the software library entries under `library/`, and the short rules in `profiles.json`. Run `python3 pack.py` and `python3 check.py` from this directory. Commit the generated `hexis.json` with its source files. It carries the full registry, practices, and library catalogue for layered configuration.

A document section has a stable override key while its heading remains unchanged. Check generated keys when renaming headings. Version changes must be reflected in `profiles.json`, `composable/manifest.yml` and the example pins. Schema 3 requires a consumer supporting the separated `library` catalogue.

## Publish and consume updates

Maintain a public GitHub repository with a `main` branch. Change the numeric `x.y.z` version for every release, including formatting changes. Commit the reference and tag the same revision. Keep `hexis.json` below 512 KiB. To check an embedded copy in a downstream repository for drift, run `python3 check.py /path/to/embedded/hexis.json`.

Consumers can fetch `main/hexis.json` over HTTPS, verify the previewed content with its SHA-256 digest, and cache installed versions locally. Pin a specific `version` in user or project configuration (an explicit project pin takes precedence) to keep builds reproducible or restore an earlier release. Keep copies of older releases when upgrading an embedded reference.
