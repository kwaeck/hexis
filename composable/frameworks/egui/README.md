# egui — Hexis Bundle

* **Bundle ID**: `egui`
* **Layer**: `frameworks/`
* **Version**: `1.0.0`
* **Category**: UI Framework Bundle (composes on `rust` + `rust-ui` + `ui-foundations`)
* **Scope**: Native Rust immediate-mode desktop (and optional WASM) UI engineering with **egui** and **eframe**, covering immediate-mode state discipline, stable `Id` scoping, layout/scrolling (`ScrollArea::show_rows`), off-UI-thread background workers with `ctx.request_repaint()`, `egui_extras`, persistence, and `egui_kittest` verification.
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md), [ui-foundations](../../foundations/ui-foundations/README.md), [rust](../../languages/rust/README.md), and [rust-ui](../../languages/rust-ui/README.md).

## Contents

* [development-guidance.md](development-guidance.md): egui / eframe immediate-mode UI practices.
* [solution-catalogue.yml](solution-catalogue.yml): Curated problem-oriented egui ecosystem crates (`eframe`, `egui_extras`, `egui_plot`, `egui_dock`, `egui_commonmark`, `egui_kittest`).
* [artifacts/README.md](artifacts/README.md):
  * [eframe-and-async-pattern.md](artifacts/eframe-and-async-pattern.md) — Clean `eframe::App` shell with background worker channel + `ctx.request_repaint()` and virtualized `ScrollArea::show_rows`.
