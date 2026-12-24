# UI Foundations — Hexis Bundle

* **Bundle ID**: `ui-foundations`
* **Layer**: `foundations/`
* **Version**: `1.0.0`
* **Scope**: Technology-independent user interface engineering principles — component/primitive reuse hierarchy, visual hierarchy, design tokens, responsive layouts, 5-state coverage, accessibility fundamentals, and rendered visual verification.
* **Composition**: Composes with [engineering-foundations](../engineering-foundations/README.md) and serves as the shared UI base for `languages/rust-ui`, `languages/web-ui`, and all UI framework bundles (`gpui`, `egui`, `vue3`, `react`).

## Contents

* [development-guidance.md](development-guidance.md): Shared UI design, interaction, state coverage, accessibility, and verification principles.
* [solution-catalogue.yml](solution-catalogue.yml): Cross-toolkit UI engineering practices.
* [artifacts/README.md](artifacts/README.md):
  * [ui-verification-protocol.md](artifacts/ui-verification-protocol.md) — Toolkit-agnostic rendered UI verification workflow.
