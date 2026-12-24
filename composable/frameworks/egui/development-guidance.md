# egui — Development Guidance

Immediate-mode Rust desktop UI practices for **egui** and **eframe**. Assumes `engineering-foundations`, `ui-foundations`, `rust`, and `rust-ui` are active.

---

## 1. Immediate-Mode Architecture & State Ownership

* **`[Recommended]`** Keep application state in plain Rust structs owned by your `eframe::App` implementation (or a domain state struct inside it), and treat `update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame)` as a pure projection from state to widgets plus event handling.
* **`[Mandatory]`** Never perform allocations, file I/O, DB queries, network calls, or expensive parsing inside `update()` every frame. Cache derived display data (formatted tables, textures `TextureHandle`, syntax-highlighted `LayoutJob`s) and recompute only when inputs change.
* **`[Recommended]`** Prefer `egui` reactive mode (the default in `eframe`): only repaint when input events arrive or when a background worker explicitly calls `ctx.request_repaint()`. Do **not** call `ctx.request_repaint()` unconditionally inside `update()` unless running a real-time animation or simulation — doing so burns 100% GPU/CPU when idle.

---

## 2. Layout, Panel Ordering & Stable `Id`s

* **`[Mandatory]`** Add outer panels (`TopBottomPanel`, `SidePanel`) **before** `CentralPanel::default().show(ctx, ...)` — `CentralPanel` consumes all remaining screen space.
* **`[Mandatory]`** Give repeated or dynamically generated widgets (`ScrollArea`, `CollapsingHeader`, `Grid`, `ComboBox`, `Window`) stable, unique `egui::Id`s (`ui.push_id(item.id, |ui| ...)`). Using loop indices when items can be inserted/reordered causes focus and open-state glitches.
* **`[Recommended]`** Use `egui::Visuals` / `Style` tokens (`ui.visuals().panel_fill`, `ui.visuals().text_color()`, `ui.visuals().error_fg_color`, `ui.visuals().weak_text_color()`) instead of hardcoding RGB colors so light and dark modes stay legible.

---

## 3. Virtualization, Tables & Ecosystem Reuse

* **`[Mandatory]`** Virtualize large lists and tables:
  * Uniform-height lists: `ScrollArea::vertical().show_rows(ui, row_height, total_rows, |ui, row_range| ...)`.
  * Multi-column data tables: `egui_extras::TableBuilder` (virtualized `body.rows(...)`).
* **`[Recommended]`** Reuse established egui ecosystem crates before building custom widgets: `egui_extras` (tables, strip layouts, image loaders), `egui_plot` (interactive 2D plots), `egui_dock` or `egui_tiles` (dockable panes), `egui_commonmark` (Markdown rendering).

---

## 4. Background Operations & Responsiveness

* **`[Mandatory]`** Run blocking I/O, HTTP, database, and compute work on background threads (or a dedicated Tokio runtime) communicating with the UI via bounded channels (`std::sync::mpsc`, `crossbeam-channel`, or `tokio::sync::mpsc`).
* **`[Mandatory]`** After sending a result to the UI channel, call `ctx.request_repaint()` from the background thread so `eframe` wakes immediately and drains the channel in `update()` via `try_recv()`.

---

## 5. Persistence, Accessibility & Testing

* **`[Recommended]`** Persist lightweight UI state via `eframe::Storage` (`persistence` feature + `serde`) and store primary domain data in explicit files/databases managed by `<app>-core`.
* **`[Recommended]`** Keep AccessKit integration enabled (supported by `eframe`/`egui`), label icon-only buttons with `.on_hover_text(...)`, and ensure keyboard shortcuts use `Modifiers::COMMAND` (Cmd on macOS, Ctrl on Linux/Windows).
* **`[Recommended]`** Use **`egui_kittest`** (`Harness`) for headless widget interaction and snapshot/layout regression tests alongside headless `<app>-core` unit tests and live visual walkthroughs.
