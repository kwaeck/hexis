# Hexis

A shared space of capabilities for AI engineering.

A versioned engineering reference for Ichor. The reference contains guidance as plain JSON. Keep organisation and product requirements in their own repositories.

## Choose the rules

Ichor embeds a copy of `hexis.json`. New projects with empty guidance start with `general`. Existing projects with guidance keep their legacy behaviour until they add `.hexis.json` at the root of their selected context repository.

1. Start from the embedded release or an explicitly installed version.
2. Optionally set personal defaults in the platform configuration directory under `ichor/hexis.json` (typically `~/.config/ichor/hexis.json` on Linux).
3. Copy `examples/formica.json` to the project's `.hexis.json` and adapt it. A file containing just `{}` opts into the defaults. Project values take precedence over personal values. The profile list replaces the earlier list. Rules replace individual keys. User rules for inactive profiles are skipped.
4. Review existing `context/development-guidance.md` and `context/solution-catalogue.yml`. These supplement the selected rules. Previously copied text stays in place until you edit it. Layered projects skip fallback bundles. Reload the project and inspect the compiled context before generating LEAP.

Example for a Rust project

```json
{
  "version": "0.1.0",
  "profiles": ["general", "rust"],
  "rules": { "rust.testing": "Run cargo test --locked --workspace before review." }
}
```

Profile and rule names use letters, digits, underscores and hyphens. Unknown project keys, empty rule text and missing pinned releases block new LEAP generation and builds. Review local overrides as carefully as any other agent instructions. Do not put secrets in them.

## Publish and consume updates

Maintain a public GitHub repository with a main branch. Change the numeric x.y.z version for every release, including formatting changes. Commit the reference and tag the same revision. Keep the JSON below 512 KiB. To bundle a release in Ichor, copy it to `crates/ichor-core/assets/hexis.json` and rebuild. Run `python3 check.py /path/to/ichor-prod` to check for drift.

Set `ICHOR_HEXIS_GITHUB=owner/repository` in the environment launching Ichor to enable update checks. Choose a source you trust. Ichor reads main/hexis.json via GitHub's raw HTTPS endpoint at startup, daily while running, or on request. The SHA-256 digest identifies the previewed content. It does not authenticate the publisher independently of GitHub.

Review the changes in Environment → Technology stack. Install saves the exact previewed version to the platform's local data directory under `ichor/hexis/`. Select it by setting the version in user or project configuration and reloading. An explicit project pin wins. Restore an earlier installed or bundled version by changing the pin. Keep copies of older releases when upgrading the embedded reference.

The technology stack picker lists embedded bundles. Set `HEXIS_COMPOSABLE_DIR` to select a legacy registry explicitly. Nearby checkouts are ignored. Set `ICHOR_MUTE_DESKTOP=1` to suppress native notifications while retaining in-app messages.
