# Rust UI — Hexis Bundle

* **Bundle ID**: `rust-ui`
* **Layer**: `languages/`
* **Version**: `1.0.0`
* **Scope**: Toolkit-independent native Rust desktop UI engineering principles (headless core crate separation, off-UI-thread I/O & frame budgets, cross-platform windowing/HiDPI/shortcuts, native desktop state persistence, and layered UI testing).
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md), [ui-foundations](../../foundations/ui-foundations/README.md), and [rust](../rust/README.md). Pair with a Rust UI toolkit bundle such as [gpui](../../frameworks/gpui/README.md) or [egui](../../frameworks/egui/README.md).

## Contents

* [development-guidance.md](development-guidance.md): Shared Rust desktop UI architecture and responsiveness principles.
* [solution-catalogue.yml](solution-catalogue.yml): Cross-toolkit Rust desktop UI crates and patterns (file dialogs, clipboard, persistence, headless core testing).
* [artifacts/README.md](artifacts/README.md): Reference workspace split pattern.
