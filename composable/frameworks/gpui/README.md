# GPUI — Hexis Bundle

* **Bundle ID**: `gpui`
* **Layer**: `frameworks/`
* **Version**: `1.0.0`
* **Scope**: Native Rust desktop application development with **GPUI** (Zed Industries) and **GPUI Component** (`gpui-component` / `gpui-kit` by Longbridge).
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md), [ui-foundations](../../foundations/ui-foundations/README.md), [rust](../../languages/rust/README.md), and [rust-ui](../../languages/rust-ui/README.md). Focuses strictly on GPUI and `gpui-component` architecture, verified APIs, component reuse, layout/theming, responsiveness, and desktop UI verification.

> [!NOTE]
> GPUI and `gpui-component` evolve rapidly. All crate modules, traits, and types referenced in this bundle have been verified against upstream `gpui` and `gpui-component` (`0.11.x` / `gpui-kit`) sources. When upgrading either crate, verify API signatures against your workspace's locked crate version before relying on them.

## Contents

* [development-guidance.md](development-guidance.md): Actionable GPUI and `gpui-component` engineering guidelines using explicit normativity levels (`[Mandatory]`, `[Recommended]`, `[Investigate]`, `[Context-dependent]`).
* [solution-catalogue.yml](solution-catalogue.yml): Problem-oriented catalogue mapping desktop UI capabilities to verified GPUI and `gpui-component` modules, rules, verification strategies, and trade-offs.
* [artifacts/README.md](artifacts/README.md): Reference implementations and selection guides:
  * [application-shell-and-entity-pattern.md](artifacts/application-shell-and-entity-pattern.md) — Startup (`gpui_component::init`, `Root::new`), `Entity`/`WeakEntity` lifecycle, `Subscription` ownership, background tasks, and `WindowExt` dialog/sheet caveats.
  * [gpui-component-selection-map.md](artifacts/gpui-component-selection-map.md) — Capability-to-component mapping prioritizing `gpui-component` primitives over custom widgets.
