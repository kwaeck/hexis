# React — Development Guidance

Modern React + TypeScript UI engineering practices. Assumes `engineering-foundations`, `ui-foundations`, and `web-ui` are active and avoids duplicating general web/HTML/CSS/security rules.

---

## 1. Component Architecture & Composition

* **`[Mandatory]`** Use functional components with strict TypeScript prop interfaces (`interface Props { ... }`). Never use class components for new code (except an explicit `ErrorBoundary` wrapper if not using an approved error-boundary helper).
* **`[Recommended]`** Compose via `children` and explicit slot props rather than proliferating boolean mode flags. Keep components cohesive: extract custom hooks (`use...`) for reusable stateful logic and pure helper functions for transformations.
* **`[Mandatory]`** Always use stable domain IDs as `key` props in lists — never array indices when items can be reordered, filtered, or inserted.
* **`[Recommended]`** Reuse accessible UI primitives from the project's approved component library or design system for dialogs, popovers, dropdowns, tabs, and comboboxes rather than hand-coding focus traps and ARIA keyboard handlers.

---

## 2. State Management & `useEffect` Discipline

* **`[Mandatory]`** Never store derived state in `useState` synchronized via `useEffect`. Compute derived values directly during render (and memoize with `useMemo` only when profiling or referential stability requires it).
* **`[Mandatory]`** Reserve `useEffect` strictly for synchronizing with external systems (DOM APIs, WebSockets, subscriptions, third-party widgets) and always return a cleanup function (including `AbortController` cancellation if fetching manually).
* **`[Recommended]`** Separate **server state** from **client UI state**:
  * **Server state** (caching, loading/error states, retries, invalidation): use the project's approved server-state/query library rather than hand-rolled `useEffect` + `useState` fetchers.
  * **Local UI state** (modals, form inputs, filters): keep local (`useState` / `useReducer`) or in URL search params when shareable/bookmarkable.
  * **Shared client state** (theme, sidebar layout, multi-step drafts): use React Context for low-frequency values or the project's approved client store for frequently updated cross-tree state.
* **`[Investigate]`** `useEffect` chains that trigger cascading `setState` calls, or global client stores holding server responses that belong in a server-state cache.

---

## 3. Forms, Validation & Routing

* **`[Recommended]`** Use the project's approved schema validation and form library (or native form actions) for non-trivial forms so field-level validation, error announcements (`aria-invalid`, `aria-describedby`), and submission pending states are consistent.
* **`[Recommended]`** Keep navigation state, pagination, sorting, and filter selections in URL search parameters via the project's approved router so browser back/forward and deep links work naturally.
* **`[Mandatory]`** Wrap route trees and independent panels in Error Boundaries so an unexpected render error degrades gracefully with a recovery action instead of white-screening the app.

---

## 4. Performance, Virtualization & Verification

* **`[Mandatory]`** Virtualize large lists and tables (hundreds to thousands of rows) using the project's approved virtualization library rather than mounting thousands of DOM nodes.
* **`[Recommended]`** Do not scatter `useMemo`, `useCallback`, and `React.memo` preemptively everywhere; profile with React DevTools Profiler (or adopt React Compiler where enabled) and optimize measured bottlenecks.
* **`[Recommended]`** Test components from the user's perspective (querying by accessible role/label, not internal component state or CSS classes) and verify critical flows visually in a real browser using the project's approved test runner and browser automation tool.
