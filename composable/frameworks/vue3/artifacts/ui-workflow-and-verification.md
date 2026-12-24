# Vue 3 UI Implementation & Visual Verification Instructions

## 1. Purpose

Provide explicit, repeatable UI implementation and verification instructions for AI agents and frontend engineers working with the `vue3` bundle.

## 2. Component-Library-First Escalation Order

Before writing custom markup or SCSS, map every required UI element using this priority order:

1. **Existing component directly** from the shared component library.
2. **Existing component with supported configuration** (props, variants, sizes, slots).
3. **Composition of existing components** via slots/children rather than adding excessive boolean flags.
4. **Documented local extension** — isolated, removable, and accompanied by a gap note explaining why the library component could not represent the requirement.
5. **New local component** only when genuinely necessary and approved.

## 3. Mandatory UI State Coverage

Every data-driven view or interactive panel must explicitly handle all five UI states:

1. **Loading**: `Spinner` or skeleton placeholder without jarring layout shift.
2. **Empty**: Clear guidance explaining why no data is shown and the next action.
3. **Partial**: Graceful degradation when optional or secondary data is unavailable.
4. **Error**: Actionable error feedback (inline message or toast + retry path) and sanitized exception reporting when configured.
5. **Success**: Active populated state matching the visual and semantic specification.

## 4. Visual Hierarchy, Layout & Accessibility

* Use theme CSS variables (`var(--...)`) for all colors, typography, spacing, and radii; never use inline `style` attributes or hardcoded hex colors.
* Prefer semantic visual relationships (`compact / normal / spacious`, `primary / secondary / tertiary` action hierarchy, page-grid alignment) over fragile magic pixel offsets.
* Localize every user-facing string — including `aria-label`, `title`, `alt`, validation messages, and toast copy — via `vue-i18n` `t('...')`.
* Verify keyboard focus order, interactive roles/labels, high contrast, and responsive behavior across target desktop and mobile viewports without clipping or horizontal overflow.

## 5. Rendered Visual Verification Protocol

Do **not** judge visual correctness from Vue SFC source code alone:

1. Run the application and render every implemented page and UI state (Loading, Empty, Error, Success, modals/drawers).
2. Capture screenshots or inspect live rendered output against the design reference / UI specification.
3. Evaluate structure, proportions, information hierarchy, spacing, alignment, typography, tokens, icons, table/list density, and action prominence.
4. Classify each discrepancy (implementation bug, wrong component configuration, missing local extension, or genuine library limitation) and fix implementation/configuration errors without compensating for library gaps with undocumented arbitrary CSS.
5. Run the project’s configured lint, style, formatting, type, unit and browser checks. Record skipped checks.
