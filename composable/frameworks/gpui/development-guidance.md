# GPUI — Development Guidance

Native Rust desktop UI engineering practices for **GPUI** and **GPUI Component** (`gpui-component` / `gpui-kit`). Assumes `engineering-foundations` and `rust` are active and avoids duplicating their general rules.

---

## 1. Application & Workspace Architecture

* **`[Mandatory]`** Call `gpui_component::init(cx)` during `Application::new().run(|cx| ...)` startup before opening windows, and wrap every window's root view in `gpui_component::Root::new(view, window, cx)`. Without `Root`, `gpui-component` overlays (dialogs, sheets, notifications, popovers) and theme propagation will not function properly.
* **`[Recommended]`** Separate pure domain logic, persistence, and background services into headless Rust library crate(s) that do **not** depend on `gpui`. Keep the GPUI crate focused on presentation, view state, focus/actions, and user interaction.
* **`[Recommended]`** Structure the UI layer around a clear shell hierarchy:
  * **Application bootstrap**: runtime initialization, global theme/keybindings, window creation.
  * **Window / workspace shell**: top-level layout (title bar, navigation/sidebar, main workspace or `DockArea`, status bar).
  * **Feature views (`Entity<V>` implementing `Render`)**: stateful screens or panels owning their child entities, subscriptions, and active async `Task`s.
  * **Presentational components (`#[derive(IntoElement)]` implementing `RenderOnce`)**: stateless, composable UI building blocks.
* **Why it matters**: Keeping domain logic outside `gpui` keeps unit/integration tests fast and headless (no GPU/windowing dependency) and prevents UI re-render concerns from leaking into business rules.

---

## 2. GPUI Entity & State Management

* **`[Mandatory]`** Retain every `Subscription` returned by `cx.observe(...)`, `cx.subscribe(...)`, or `cx.observe_window_bounds(...)` (for example, in a `_subscriptions: Vec<Subscription>` field on the owning entity). Dropping a `Subscription` immediately unsubscribes it silently.
* **`[Mandatory]`** Never create persistent child entities (such as `InputState`, `TableState`, or stateful sub-views) inside `Render::render` or inside `WindowExt::open_dialog` / `WindowExt::open_sheet` builder closures. Those closures run on every rebuild/re-render; creating entities inside them destroys user input, scroll position, and focus on every frame. Create persistent entities once in `new(...)` or before opening the overlay and capture their `Entity<T>` handles.
* **`[Mandatory]`** Avoid re-entrant `entity.update(cx, ...)` calls on an entity that is already borrowed mutably in the current call stack — GPUI panics on overlapping mutable entity borrows. Emit events (`cx.emit(...)`) or defer follow-up work when coordinating updates between related entities.
* **`[Recommended]`** Keep state at the lowest owning scope:
  * Local ephemeral UI state (hovered/expanded toggles, form inputs): in the owning view `Entity`.
  * Shared cross-panel state within a window: in a shared model `Entity<M>` observed by interested views via `cx.observe` / `cx.subscribe`.
  * True application-wide singletons (theme, settings, registries): via GPUI `Global` (`cx.set_global` / `cx.global::<T>()`).
* **`[Recommended]`** Call `cx.notify()` only when observable view state actually changes. Unconditional `cx.notify()` inside `render` causes continuous 100% GPU/CPU frame loops.
* **`[Recommended]`** Capture `WeakEntity<Self>` (provided by `cx.spawn(async move |this, cx| ...)`) in async tasks rather than strong `Entity<Self>` handles so closed views can be dropped cleanly.

---

## 3. Component Composition

* **`[Recommended]`** Prefer `#[derive(IntoElement)]` + `RenderOnce` for stateless visual components (cards, list rows, badges, headers, toolbars) and reserve `Entity<T>` + `Render` for components that own mutable state, focus handles, subscriptions, or async tasks.
* **`[Recommended]`** Compose via child/slot builder methods (`ParentElement`, `.child(...)`, `.children(...)`, typed header/content slots) and `gpui::prelude::FluentBuilder` (`.when(cond, |el| ...)`, `.when_some(opt, |el, v| ...)`) rather than proliferating boolean configuration flags.
* **`[Investigate]`** A single `render()` method exceeding ~150–200 lines of deeply nested `div()` chains. Extract private `fn render_header(&self, ...) -> impl IntoElement` helpers or dedicated `RenderOnce` sub-components along clear visual boundaries.

---

## 4. Layout, Typography & Theming

* **`[Mandatory]`** Use `gpui_component::ActiveTheme` (`cx.theme()`) semantic tokens (`cx.theme().background`, `cx.theme().foreground`, `cx.theme().muted_foreground`, `cx.theme().border`, `cx.theme().accent`, `cx.theme().danger`, etc.) instead of hardcoded hex/RGB colors for standard UI surfaces and text.
* **`[Recommended]`** Use `rems(...)` for typography and proportional spacing so text scales consistently with user/theme font-size settings, and `px(...)` for hairline borders, icons, and fixed structural chrome.
* **`[Recommended]`** Use `gpui_component`'s `h_flex()` / `v_flex()` helpers and `StyledExt` utilities alongside GPUI's Taffy flexbox layout primitives (`flex_1()`, `gap_*()`, `p_*()`, `items_center()`, `justify_between()`).
* **`[Recommended]`** Establish a clear typographic hierarchy (display/title, section heading, body, caption/metadata, monospace for code/IDs/logs) and verify readability in both light and dark themes.
* **When exceptions apply**: Data visualizations, syntax highlighting, or domain-specific status semantics (e.g., diff additions/deletions) may define explicit palette tokens, provided they are centralized in a theme-aware helper supporting both light and dark modes.

---

## 5. Existing GPUI Component Capabilities (Reuse First)

* **`[Mandatory]`** Prioritize existing GPUI and `gpui-component` capabilities before building custom widgets. Follow this escalation order (see [artifacts/gpui-component-selection-map.md](artifacts/gpui-component-selection-map.md)):
  1. Use an existing `gpui-component` widget directly.
  2. Configure an existing `gpui-component` widget via its supported builder/style APIs.
  3. Compose multiple existing `gpui-component` widgets into a local `RenderOnce` or `Render` view.
  4. Build a small, isolated local extension or custom `Element` only when the library genuinely cannot express the required interaction or layout.
* **`[Investigate]`** Any custom implementation of text inputs, dropdowns/selects, modals/dialogs, split panes, tabs, tables, tooltips, popovers, notifications, scrollbars, or Markdown rendering. `gpui-component` already provides mature, theme-integrated, keyboard-aware implementations for all of these (`input`, `select`, `combobox`, `dialog`, `sheet`, `resizable`, `dock`, `tab`, `table`, `tooltip`, `popover`, `notification`, `scroll`, `text`, `command`, `tree`, `diff`, `empty`).

---

## 6. Responsive & Resizable Layouts

* **`[Mandatory]`** On flex children that contain scrollable regions, tables, or truncating text, apply `.min_w_0()` (in horizontal flex) or `.min_h_0()` (in vertical flex) together with `.flex_1()` and `.overflow_hidden()`. Without `min_w_0` / `min_h_0`, Taffy's default `min-size: auto` allows content to push panes beyond the window bounds and break scrolling or truncation.
* **`[Recommended]`** Use `gpui_component::resizable` (`h_resizable`, `v_resizable`, `resizable_panel`, `ResizableState`) for user-resizable split panes and `gpui_component::dock` (`DockArea`) for multi-panel IDE/workspace layouts with draggable tabs and serializable layouts.
* **`[Recommended]`** Enforce sensible minimum and default panel widths/heights (`size`, `size_range`) and test narrow and wide window dimensions so toolbars, headers, and forms degrade gracefully instead of clipping controls.

---

## 7. Focus & Keyboard Interaction

* **`[Recommended]`** Make every primary interactive surface keyboard-accessible:
  * Define typed actions with `gpui::actions!(namespace, [ActionA, ActionB])` and bind shortcuts via `cx.bind_keys([KeyBinding::new(..., Some("KeyContext"))])`.
  * Scope shortcuts using `.key_context("...")` and `.on_action(cx.listener(...))` on focus-tracked containers (`.track_focus(&self.focus_handle)`).
  * Use `secondary-...` in keybindings (`cmd` on macOS, `ctrl` on Linux/Windows) rather than hardcoding `cmd-...` or `ctrl-...`.
* **`[Mandatory]`** Use `FocusTrapElement` (or `gpui-component`'s `Dialog` / `Sheet`, which manage modal focus) so keyboard navigation does not leak behind open modals.
* **`[Mandatory]`** When setting initial focus inside `window.open_dialog(...)`, guard it with a one-time flag (e.g., `Cell::new(true)` checked via `if initial_focus.replace(false) { ... }`). Calling `.focus(window, cx)` unconditionally inside a dialog builder steals focus on every rebuild.
* **`[Recommended]`** Display keyboard shortcuts consistently with `gpui_component::kbd::Kbd` and provide a searchable command palette (`gpui_component::command`) for action-rich desktop applications.

---

## 8. Accessibility

* **`[Recommended]`** Be realistic about current GPUI platform accessibility maturity: GPUI's native screen-reader bridge is actively evolving across OSes (for example, `gpui-base` provides macOS accessibility helpers and reduced-motion utilities, while cross-platform AT coverage varies). Never invent nonexistent ARIA attributes or assume browser-like DOM semantics.
* **`[Mandatory]`** Build strong foundational accessibility into every view:
  * Full keyboard navigability and predictable tab/focus order.
  * Clear, theme-consistent visible focus indicators on interactive controls.
  * Text and control contrast meeting readable desktop standards in both light and dark themes.
  * Proportional text sizing (`rems`) without overlapping clipped labels.
  * Respect reduced-motion preferences (`gpui_base` reduce-motion support) for non-essential animations.
  * Never rely on color alone to communicate status or errors; pair color with icons, badges, or text labels.

---

## 9. Scrollable & Virtualised Content

* **`[Mandatory]`** Never render unbounded or large collections (hundreds to tens of thousands of rows, log lines, or feed items) as a flat `div().children(...)` list. Always virtualize large datasets.
* **`[Recommended]`** Match the scrolling primitive to the workload:
  * **Small/moderate static content**: `.overflow_y_scrollbar()` (from `gpui_component::scroll::ScrollableElement`) or `Scrollbar::vertical(&scroll_handle)` with `gpui::ScrollHandle`.
  * **Large uniform-height lists**: GPUI's `uniform_list` or `gpui_component::list`.
  * **Large variable-size lists**: `gpui_component::{v_virtual_list, h_virtual_list, VirtualListScrollHandle}`.
  * **Structured multi-column datasets**: `gpui_component::table` (`Table`, `TableState`, `TableDelegate`) with fixed/resizable columns and virtualized rows.
  * **Hierarchical data**: `gpui_component::tree`.
* **`[Recommended]`** Persist `ScrollHandle` / `VirtualListScrollHandle` on the owning `Entity` so scroll position survives re-renders.

---

## 10. Document Presentation & Editing

* **`[Recommended]`** Use `gpui_component::text::TextView` (`TextView::markdown`, `TextView::html`, `TextViewState`) for read-only rich documentation, notes, and formatted previews rather than hand-parsing Markdown into ad-hoc `div()` trees.
* **`[Recommended]`** Use `gpui_component::input` for text entry:
  * `Input` + `InputState` for single-line form fields (and `NumberInput`, `OtpInput`, `Combobox` where applicable).
  * `Textarea` for multi-line plain text.
  * `Editor` (rope-backed with `Rope`, syntax highlighting via `highlighter`, line numbers, and LSP hooks) for source code, structured specs, or large editable documents.
* **`[Recommended]`** Use `gpui_component::diff` for read-only patch/diff inspection instead of rendering raw colored lines by hand.

---

## 11. Background Operations & UI Responsiveness

* **`[Mandatory]`** Never perform blocking filesystem I/O, SQLite/database queries, HTTP requests, subprocess execution, or heavy parsing on the GPUI foreground/UI thread. Doing so freezes input, animations, and window resizing.
* **`[Mandatory]`** Offload blocking or async work onto `cx.background_executor().spawn(...)` (or an integrated async runtime bridged cleanly off the UI thread) and marshal results back onto the UI thread via `cx.spawn(async move |this, cx| ...)` using `this.update(cx, |view, cx| { ...; cx.notify(); })`.
* **`[Recommended]`** Store `Task<()>` handles for cancellable or replaceable operations (such as search-as-you-type, file loading, or refresh requests) as fields on the owning entity. Replacing `self.load_task = Some(new_task)` automatically cancels the stale in-flight task when the old `Task` is dropped, preventing out-of-order stale updates.
* **`[Investigate]`** `.detach()` calls on long-running or repeated background tasks. Use `.detach()` only for intentionally fire-and-forget work that cannot race with view state or leak resources on view teardown.

---

## 12. Native Window Behaviour

* **`[Recommended]`** Use `gpui_component::TitleBar` and `window_border()` when building custom-chrome desktop windows so window dragging, double-click zoom/maximize, macOS traffic-light insets, and Linux/Windows window controls behave natively.
* **`[Recommended]`** Use `gpui_component::native_menu` for OS-native menu bars where appropriate, and `WindowExt` (`open_dialog`, `open_alert_dialog`, `open_sheet`, `push_notification`) for modal and non-modal window overlays.
* **`[Recommended]`** Handle window close requests cleanly (`window.on_window_should_close` / prompt on unsaved changes) and persist/restore window bounds sensibly without trapping windows off-screen when monitor layouts change.

---

## 13. Error & Empty States

* **`[Mandatory]`** Every data-driven view must handle four states explicitly rather than showing a blank rectangle or panicking:
  1. **Loading**: `gpui_component::skeleton::Skeleton`, `Spinner`, or `Progress` (avoid jarring layout shift where possible).
  2. **Empty**: `gpui_component::empty::Empty` (`Empty::new().header(...).content(...)`) with a clear explanation and primary next action when applicable.
  3. **Error**: Inline `gpui_component::alert::Alert` for blocking view failures (with a retry or recovery action) and `Notification` (`window.push_notification`) for transient action feedback.
  4. **Populated / Success**: The active content view.
* **`[Recommended]`** Translate technical Rust errors into clear user-facing messages at the UI boundary while logging full structured error chains via `tracing`.

---

## 14. Cross-Platform Considerations

* **`[Recommended]`** Test and account for platform differences across macOS (Metal), Linux (Wayland/X11 + Vulkan/wgpu), and Windows (DirectX/wgpu):
  * **Window chrome**: macOS reserves top-left traffic-light space; Linux/Windows place controls top-right or rely on compositor decorations. `gpui_component::TitleBar` abstracts much of this — do not hardcode macOS-only left padding unconditionally.
  * **Shortcuts**: Use `secondary` instead of `cmd`/`ctrl` so copy/paste/save/palette shortcuts feel native on all OSes.
  * **Fonts**: Do not assume a single OS-specific font exists everywhere; bundle required UI/mono fonts or specify sensible fallback font families.
  * **HiDPI / fractional scaling**: Avoid hardcoded pixel assumptions for text height or fixed button widths that clip at 125%/150% scaling or with longer localized strings.

---

## 15. Practical UI Verification

* **`[Recommended]`** Layer verification to match what can be tested fast and reliably:
  1. **Headless core tests (`cargo test`)**: Test all domain logic, state transitions, persistence, and formatting without GPUI.
  2. **GPUI entity & interaction tests (`#[gpui::test]`, `TestAppContext`, `VisualTestContext`)**: Verify view initialization, `cx.notify()` updates, action dispatch, focus transitions, keyboard shortcuts, and empty/error state rendering without manual clicking.
  3. **Debug inspector**: Use `gpui-component`'s built-in inspector (`inspector` feature / debug assertions) to inspect element bounds, styles, and layout hierarchy during development.
  4. **Targeted visual & interaction walkthrough**: Before finishing a UI slice, launch the app and verify light & dark themes, narrow & wide window resizing, keyboard navigation, scrolling/virtualization smoothness, and error/empty states.
* **`[Mandatory]`** Do not judge visual alignment, clipping, or overflow from Rust source code alone; run the application or visual test harness to confirm rendered behavior.
