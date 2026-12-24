# Node Basic UI (Standalone Node Application) — Hexis Bundle

* **Bundle ID**: `web-ui`
* **Layer**: `languages/`
* **Version**: `1.0.0`
* **Category**: UI Base Bundle (works standalone for Node Basic UI, or as the base for `vue3` / `react`)
* **Scope**: Standalone Node.js + TypeScript web UI applications (server-served HTML/CSS/TypeScript or Vite-bundled lightweight client UI without a heavy SPA framework). Covers Node runtime & package manager hygiene, clean server/UI separation, semantic HTML, CSS design tokens, responsive layout, accessibility, UI state coverage, security (XSS/CSRF), and browser-rendered visual verification.
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md) and [ui-foundations](../../foundations/ui-foundations/README.md). Use standalone for lightweight Node UI apps, or pair with [vue3](../../frameworks/vue3/README.md) or [react](../../frameworks/react/README.md).

## Contents

* [development-guidance.md](development-guidance.md): Standalone Node.js UI engineering and UI design/verification guidance using explicit normativity levels (`[Mandatory]`, `[Recommended]`, `[Investigate]`, `[Context-dependent]`).
* [solution-catalogue.yml](solution-catalogue.yml): Curated problem-oriented Node.js + lightweight web UI catalogue with alternatives and trade-offs.
* [artifacts/README.md](artifacts/README.md): Reference patterns and UI verification workflow:
  * [ui-workflow-and-verification.md](artifacts/ui-workflow-and-verification.md) — UI layout, design-token hierarchy, 5-state coverage, accessibility checklist, and rendered browser verification instructions.
  * [standalone-node-ui-pattern.md](artifacts/standalone-node-ui-pattern.md) — Clean standalone Node HTTP server + TypeScript UI architecture with safe DOM updates, Zod validation, and graceful shutdown.
