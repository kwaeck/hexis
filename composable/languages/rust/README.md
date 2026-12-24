# Rust — Hexis Bundle

* **Bundle ID**: `rust`
* **Layer**: `languages/`
* **Version**: `1.0.0`
* **Scope**: Idiomatic Rust engineering practices, Cargo workspace layout, ownership and data structures, error handling, async/concurrency, resource and subprocess lifecycle, `unsafe` discipline, cross-platform hygiene, and a curated problem-oriented crate catalogue.
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md). Pair with [rust-ui](../rust-ui/README.md) + [gpui](../../frameworks/gpui/README.md) or [egui](../../frameworks/egui/README.md) for native desktop applications, and add-ons under `../../addons/`.

## Contents

* [development-guidance.md](development-guidance.md): Actionable Rust guidelines using explicit normativity levels (`[Mandatory]`, `[Recommended]`, `[Investigate]`, `[Context-dependent]`).
* [solution-catalogue.yml](solution-catalogue.yml): Curated catalogue of established Rust crates and patterns organized by problem domain, including suitability, alternatives, and trade-offs.
* [artifacts/README.md](artifacts/README.md): Reference patterns:
  * [error-handling-pattern.md](artifacts/error-handling-pattern.md) — Library (`thiserror`) vs application (`anyhow`) error boundary pattern.
  * [subprocess-and-async-lifecycle.md](artifacts/subprocess-and-async-lifecycle.md) — Subprocess timeouts, bounded output, cancellation, and blocking-work isolation.
