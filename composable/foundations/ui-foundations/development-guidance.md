# UI Foundations — Development Guidance

Technology-independent UI engineering principles shared across desktop (`rust-ui`, `gpui`, `egui`) and web (`web-ui`, `vue3`, `react`) applications. Assumes `engineering-foundations` is active.

---

## 1. Reuse-First Component Escalation

* **`[Mandatory]`** Always prioritize existing platform primitives and design-system components before building custom widgets:
  1. Use an existing library/platform component directly.
  2. Configure it via supported variants, sizes, slots, and tokens.
  3. Compose existing components rather than adding boolean prop explosions.
  4. Document and isolate a local extension only when the library genuinely cannot express the requirement.
  5. Build a custom widget only as a last resort, isolated and removable.
* **Why it matters**: Custom reimplementations of inputs, dialogs, tables, and scrollbars routinely break keyboard navigation, focus handling, theming, and edge cases.

---

## 2. Visual Hierarchy, Design Tokens & Theming

* **`[Mandatory]`** Express colors, typography, spacing, and radii through semantic theme tokens (background, surface, foreground, muted, border, accent, success, warning, danger) rather than scattered hardcoded hex values or arbitrary pixel tweaks.
* **`[Recommended]`** Design around explicit visual relationships (`compact / normal / spacious`, `primary / secondary / tertiary` action prominence, clear typographic scale, tabular numerals for metrics/tables) and verify readability in both light and dark modes.
* **`[Mandatory]`** Never communicate status or errors through color alone; pair color with text labels, icons, or structural cues.

---

## 3. Mandatory Five-State UI Coverage

* **`[Mandatory]`** Every data-driven view or async workflow must handle all five states explicitly:
  1. **Loading**: Clear progress indicator, spinner, or skeleton; prevent duplicate submissions while in flight.
  2. **Empty**: Concise explanation of why nothing is shown plus a primary next action when appropriate.
  3. **Partial / Degraded**: Graceful fallback when optional data or secondary panels fail independently.
  4. **Error**: Actionable, human-readable error message with a retry or recovery path (never blank screens or silent failures).
  5. **Success**: Populated active state matching semantic and visual requirements.

---

## 4. Responsive Layout, Focus & Accessibility

* **`[Recommended]`** Design layouts to adapt cleanly across narrow and wide viewports/windows without clipping controls, overlapping text, or unintended horizontal overflow.
* **`[Mandatory]`** Ensure complete keyboard operability: logical tab/focus order, visible focus indicators, modal focus trapping, and `Escape` dismissal for overlays.
* **`[Recommended]`** Respect user motion and scaling preferences (reduced motion, HiDPI / font scaling) and verify legible contrast across all interactive states (default, hover, focus, active, disabled).

---

## 5. Rendered Visual Verification

* **`[Mandatory]`** Never judge visual alignment, spacing, truncation, contrast, or interaction correctness from source code alone. Always render the running UI and verify it visually and interactively (see [artifacts/ui-verification-protocol.md](artifacts/ui-verification-protocol.md)).
* **`[Recommended]`** Keep business/domain logic outside UI view components so core behavior is tested headlessly while UI verification focuses on rendering, state wiring, focus, and visual fidelity.
