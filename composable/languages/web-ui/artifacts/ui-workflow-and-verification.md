# Standalone Node UI — Implementation & Visual Verification Instructions

## 1. Purpose

Provide clear, actionable UI design, implementation, and browser verification instructions for standalone Node.js web UI applications so both engineers and AI agents produce polished, accessible, maintainable interfaces without framework bloat.

## 2. UI Implementation Priority Order

1. **Native HTML & CSS first**: Use `<dialog>`, `<details>`, `<form>`, `<button>`, CSS Grid/Flexbox, and CSS custom properties before reaching for JavaScript widget libraries.
2. **Design tokens before component styles**: Define semantic tokens in `tokens.css` (surface, text, muted text, border, accent, success/warning/danger, spacing scale, radii, font stacks) and consume them everywhere.
3. **Composable UI primitives**: Extract small, reusable DOM/template builders (`renderCard`, `renderEmptyState`, `renderAlert`, `showToast`, `openConfirmDialog`) instead of duplicating markup across pages.
4. **Targeted library only when justified**: Introduce a focused library (e.g., charting, rich table virtualization, syntax highlighting) only when native primitives cannot cleanly solve the problem.

## 3. Mandatory Five-State Coverage

Every data-driven panel or async workflow must implement and verify:

* **Loading**: Visible progress/skeleton indicator; disable duplicate submit buttons while in flight.
* **Empty**: Clear explanation of the empty state + primary call-to-action where appropriate.
* **Partial**: Graceful fallback when optional metadata or secondary widgets fail independently.
* **Error**: Clear, human-readable error message (`role="alert"`) with a retry or recovery path.
* **Success**: Active populated state with clear information hierarchy.

## 4. Visual & Accessibility Review Checklist

* [ ] **Hierarchy**: Clear visual distinction between page title, section headings, body text, metadata, and primary vs secondary actions.
* [ ] **Responsive layout**: Verified at desktop (≥ 1280px) and narrow/mobile (~375px–640px) widths with zero horizontal overflow or clipped controls.
* [ ] **Themes & contrast**: Verified in both light and dark modes with readable contrast (≥ 4.5:1 body text, ≥ 3:1 UI controls).
* [ ] **Keyboard & focus**: Every control reachable via `Tab`, dialogs trap focus and close on `Escape`, visible `:focus-visible` indicator on all interactive elements.
* [ ] **Semantic HTML**: Landmarks (`<header>`, `<nav>`, `<main>`), proper `<label for="...">`, and `aria-live` feedback for dynamic status updates.
* [ ] **Safe rendering**: Zero untrusted `.innerHTML` interpolation; tested with `<script>` / quote characters in sample data.

## 5. Rendered Visual Verification Protocol

Do **not** judge UI quality from source code alone:

1. Start the standalone Node server locally.
2. Open the running application in a real browser (or run Playwright tests with screenshots).
3. Exercise all five UI states (Loading, Empty, Partial, Error, Success), form validation errors, modals, and theme/viewport switches.
4. Inspect layout alignment, spacing, typography, truncation/overflow, and console/network errors (zero uncaught console errors or failed asset requests).
5. Fix implementation or token issues directly — do not patch over layout bugs with fragile magic `z-index` or negative-margin hacks.
