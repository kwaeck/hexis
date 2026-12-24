# Web UI — Development Guidance

Engineering and UI guidelines for standalone Node.js web UI applications (local tools, internal dashboards, control panels, and lightweight web apps that do not justify a full SPA framework). Composes with `engineering-foundations` and uses the four normativity levels: `[Mandatory]`, `[Recommended]`, `[Investigate]`, and `[Context-dependent]`.

---

## 1. Runtime, Package Manager & Project Structure

* **`[Mandatory]`** Detect and respect the project's lockfile (`pnpm-lock.yaml`, `package-lock.json`, `bun.lockb`, `yarn.lock`). Never mix package managers in the same repository, and pin the expected Node.js LTS version (`engines.node` in `package.json`).
* **`[Recommended]`** Use **TypeScript in strict mode** (`"strict": true`, `"noUncheckedIndexedAccess": true`) with ESM (`"type": "module"`). Avoid `any`; narrow untrusted payloads at HTTP/DOM boundaries with `zod`.
* **`[Recommended]`** Keep server, shared types/schemas, and browser UI cleanly separated so the application runs as a single self-contained Node process:
  ```text
  src/
  ├── server/          # Node HTTP server (Hono / Fastify / Express / node:http), API routes, static serving
  ├── shared/          # Shared TypeScript types & Zod schemas used by both server and UI
  └── ui/              # Standalone browser UI (semantic HTML, CSS tokens, modular TS views/components)
      ├── styles/      # tokens.css, layout.css, components.css
      ├── components/  # Reusable UI primitives (dialogs, toasts, tables, empty/error states)
      └── main.ts      # Entry point & event wiring
  ```
* **`[Context-dependent]`** Use **Vite** when the UI benefits from TypeScript bundling, CSS imports, and fast HMR; for ultra-minimal zero-build tools, Node 22+ native TypeScript stripping (`node --experimental-strip-types` or `tsx`) + server-rendered HTML templates + static CSS/JS is a clean alternative.

---

## 2. Standalone Server & Lifecycle Hygiene

This section applies only when the application owns a Node.js HTTP server. A browser client served by another runtime inherits that project’s service contract. Build tools alone never require a Node server.

* **`[Mandatory]`** Handle `SIGINT` and `SIGTERM` gracefully (close the HTTP server, flush open resources, terminate child processes) and bind to `127.0.0.1` by default for local-only standalone tools unless the user explicitly configures a public bind address.
* **`[Mandatory]`** Validate all incoming request params, query strings, and JSON bodies with a schema (`zod`) before touching disk, databases, or subprocesses. Enforce sensible JSON body size limits.
* **`[Recommended]`** Use a single lightweight HTTP router (**Hono** or **Fastify**; `node:http` for tiny zero-dependency tools) to serve both the static UI bundle and local JSON/HTML endpoints from the same origin, avoiding unnecessary CORS complexity.
* **`[Recommended]`** Keep all filesystem/subprocess/domain logic in testable TypeScript modules independent of HTTP request/response objects.

---

## 3. UI Architecture & Component Composition (Without Framework Bloat)

* **`[Recommended]`** Prefer native browser primitives before adding JS libraries:
  * `<dialog>` (with `.showModal()`) for modal dialogs and focus trapping.
  * `<details>` / `<summary>` for collapsible accordions.
  * Native `<form>`, `<label>`, `<input>`, `<select>`, and `FormData` for forms and validation.
  * `<button type="button">` / `<a href="...">` with real semantic roles instead of clickable `<div>`s.
* **`[Recommended]`** Structure client-side UI around small, focused view/component modules that take typed data and return DOM nodes (or safe template literals via a tiny library like `lit-html` when dynamic updates become frequent).
* **`[Investigate]`** Manually concatenating HTML strings with `.innerHTML` for complex reactive UIs. If a standalone app grows past ~5–8 heavily interactive, cross-synced views, evaluate promoting it to a component framework (`vue3-ui`) rather than reinventing a virtual DOM.

---

## 4. UI Design Tokens, Layout & Visual Hierarchy

* **`[Mandatory]`** Reuse the project’s central design tokens or define a shared stylesheet using CSS custom properties (`--color-bg`, `--color-surface`, `--color-text`, `--color-text-muted`, `--color-border`, `--color-accent`, `--color-danger`, `--space-*`, `--radius-*`, `--font-sans`, `--font-mono`). Do not scatter hardcoded hex colors or inline `style="..."` attributes across components.
* **`[Recommended]`** Support both light and dark color schemes cleanly via `prefers-color-scheme` (and an optional explicit `data-theme="light|dark"` toggle) using semantic token overrides.
* **`[Recommended]`** Use modern native CSS layout (`display: grid`, `display: flex`, `gap`, `clamp()`, container queries `@container`) instead of fragile pixel-positioned layouts or heavy CSS frameworks unless a utility system is intentionally chosen.
* **`[Recommended]`** Maintain clear visual hierarchy:
  * Distinct primary / secondary / destructive action prominence.
  * Generous, consistent spacing rhythm and readable line lengths (`max-width: 65ch`–`75ch` for prose).
  * Tabular numerals (`font-variant-numeric: tabular-nums`) and monospace fonts for IDs, timestamps, metrics, and logs.
  * `min-width: 0` / `min-height: 0` on flex/grid children that scroll or truncate so content never blows out the viewport.

---

## 5. Mandatory UI State Coverage

* **`[Mandatory]`** Every data-driven view or async action must explicitly render and handle all five UI states (see [artifacts/ui-workflow-and-verification.md](artifacts/ui-workflow-and-verification.md)):
  1. **Loading**: Clear spinner, progress indicator, or skeleton placeholder (disable duplicate submissions while in flight).
  2. **Empty**: Helpful empty state explaining why nothing is shown and offering a primary next action.
  3. **Partial**: Graceful degradation when optional fields or secondary panels fail to load.
  4. **Error**: Actionable inline error banner or toast with a retry option — never silent console-only failures or blank screens.
  5. **Success**: Active populated UI state.

---

## 6. Accessibility (a11y) & Keyboard Interaction

* **`[Mandatory]`** Follow semantic HTML and WCAG 2.1 AA fundamentals:
  * Proper landmark elements (`<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`) and sequential heading levels (`<h1>` → `<h2>` → `<h3>`).
  * Every form control paired with a `<label for="...">` (or `aria-label` for icon-only buttons).
  * Full keyboard operability (`Tab`, `Shift+Tab`, `Enter`, `Space`, `Escape` to close modals/popovers) with clearly visible `:focus-visible` outlines.
  * Live status announcements (`role="status"`, `aria-live="polite"` for toasts/loading; `role="alert"` for errors).
  * Sufficient text and control contrast (≥ 4.5:1 for normal text, ≥ 3:1 for large text and UI controls) in both light and dark modes; never convey status by color alone.
  * Respect `@media (prefers-reduced-motion: reduce)` for transitions and animations.

---

## 7. Web Security Fundamentals (XSS, CSRF & CSP)

* **`[Mandatory]`** Never insert untrusted or dynamic strings into `.innerHTML`, `outerHTML`, or `insertAdjacentHTML`. Use `.textContent`, DOM APIs (`document.createElement`), or an auto-escaping template engine.
* **`[Mandatory]`** Set secure HTTP response headers (`Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`) on HTML responses.
* **`[Mandatory]`** Protect state-changing endpoints against CSRF (SameSite cookies + CSRF token or explicit non-simple header/origin check) whenever authentication or cookies are present.

---

## 8. Linting, Testing & Rendered Visual Verification

* **`[Mandatory]`** Run TypeScript type checking (`tsc --noEmit`), linting/formatting (**Biome** or **ESLint + Prettier**), and automated tests before considering work complete.
* **`[Mandatory]`** Do **not** judge UI correctness from HTML/CSS/TS source code alone. Launch the project using its documented entry point and visually verify the rendered interface in a real browser (manually and/or via Playwright) across:
  * Desktop and narrow/mobile viewports (no clipping or unintended horizontal overflow).
  * Light and dark themes.
  * Keyboard-only navigation and focus visibility.
  * Loading, Empty, Error, and Success states.
* **`[Recommended]`** Use **Vitest** (or `node:test`) for server/shared/DOM unit tests and **Playwright** for end-to-end UI workflows using accessible locators (`getByRole`, `getByLabel`, `data-testid`).
