# Rendered UI Verification Protocol

## 1. Purpose

Provide a consistent, toolkit-agnostic verification pass for every UI change before sign-off.

## 2. Verification Steps

1. **Render the live UI** (desktop window or browser) across all implemented states: Loading, Empty, Partial, Error, and Success.
2. **Check visual hierarchy & layout**:
   * Structure, alignment, spacing rhythm, typography scale, and action prominence match intent.
   * No clipped text, overlapping controls, or unintended horizontal overflow at both narrow and wide sizes.
3. **Check themes & contrast**:
   * Both light and dark themes (where supported) maintain readable text and control contrast.
   * Status/error indicators never rely on color alone.
4. **Check keyboard & focus**:
   * Primary workflows work via keyboard (`Tab`, `Shift+Tab`, `Enter`, `Space`, `Escape`).
   * Modals/dialogs trap focus and restore focus cleanly on close.
5. **Classify & fix discrepancies**:
   * Fix implementation and configuration bugs directly rather than compensating with fragile styling hacks.
   * Document any genuine toolkit/library limitation explicitly.
