# Hexis

A shared space of capabilities for AI engineering.

A versioned, data-only engineering reference packaged as plain JSON. Keep organisation and product requirements in their own repositories.

## Browse the engineering library

The [bundle registry](composable/README.md) contains engineering and UI foundations, Rust, Rust UI, Python and Web UI, GPUI, egui, FastAPI, Django, Vue 3, React, Vault, Kafka, ClickHouse and MariaDB. The [manifest](composable/manifest.yml) defines dependency and conflict rules and nine starting stacks. Each bundle has human-readable guidance, a solution catalogue and supporting examples or checklists.

Use bundle IDs directly in the profile list. Selecting `fastapi` includes Python and engineering foundations. Selecting both Django and FastAPI reports the conflict for review. The `general` profile includes engineering foundations. Add `local-first` for offline behaviour. Rules and solution recommendations only enter the compiled reference through selected profiles or their dependencies.

## Choose the rules

Consuming tools can embed a copy of `hexis.json` or load a pinned release. Projects opt into layered configuration by adding `.hexis.json` at the root of their repository or context directory.

1. Start from an embedded release or an explicitly installed version.
2. Optionally set user-level defaults in your tool's platform configuration directory (for example, `~/.config/hexis/hexis.json` on Linux).
3. Copy `examples/local-first-app.json` to the project's `.hexis.json` and adapt it. A file containing just `{}` opts into the defaults. Project values take precedence over user defaults. The profile list replaces the earlier list. Rules replace individual keys. User rules for inactive profiles are skipped.
4. Review existing `context/development-guidance.md` and `context/solution-catalogue.yml`. These supplement the selected rules. Reload the project and inspect the compiled context before generating [LEAP](https://github.com/safitudo/leap) specifications or running builds.

Example for a Rust project

```json
{
  "version": "0.2.0",
  "profiles": ["general", "rust"],
  "rules": { "rust.testing": "Run cargo test --locked --workspace before review." }
}
```

Profile and rule names use letters, digits, underscores and hyphens. Unknown project keys, empty rule text and missing pinned releases block new LEAP generation and builds. Review local overrides as carefully as any other agent instructions. Do not put secrets in them.

## Maintain the reference

Edit the Markdown, YAML and examples under `composable/` and the short rules in `profiles.json`. Run `python3 pack.py` and `python3 check.py` from this directory. Commit the generated `hexis.json` with its source files. It carries the full registry along with the selected guidance and solution summaries for layered configuration.

A document section has a stable override key while its heading remains unchanged. Check generated keys when renaming headings. Version changes must be reflected in `profiles.json`, `composable/manifest.yml` and the example pins. Schema 2 requires a consumer supporting the full registry.

## Publish and consume updates

Maintain a public GitHub repository with a `main` branch. Change the numeric `x.y.z` version for every release, including formatting changes. Commit the reference and tag the same revision. Keep `hexis.json` below 512 KiB. To check an embedded copy in a downstream repository for drift, run `python3 check.py /path/to/embedded/hexis.json`.

Consumers can fetch `main/hexis.json` over HTTPS, verify the previewed content with its SHA-256 digest, and cache installed versions locally. Pin a specific `version` in user or project configuration (an explicit project pin takes precedence) to keep builds reproducible or restore an earlier release. Keep copies of older releases when upgrading an embedded reference.
