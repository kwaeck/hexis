# GPUI Component Selection Map

## 1. Purpose

Help engineers and AI agents pick verified `gpui-component` (`gpui-kit`) modules before writing custom GPUI widgets.

## 2. Escalation Order

1. **Use directly** from `gpui-component`.
2. **Configure** via supported builder methods, variants, sizes, and theme tokens.
3. **Compose** existing `gpui-component` widgets inside a local `RenderOnce` or `Render` view.
4. **Custom widget / `Element`** only when the library genuinely cannot represent the required interaction or visual structure; document why and keep it isolated.

## 3. Verified Capability-to-Module Map (`gpui-component` 0.11.x)

| UI Need | Primary `gpui-component` Module / Type | Notes & Alternatives |
| :--- | :--- | :--- |
| **Window root & overlays** | `Root`, `WindowExt` | Mandatory top-level wrapper for dialogs, sheets, popovers, notifications. |
| **Window chrome** | `TitleBar`, `WindowBorder`, `window_border()` | Handles cross-platform titlebar controls and macOS traffic-light insets. |
| **Split panes** | `resizable` (`h_resizable`, `v_resizable`, `ResizablePanelGroup`, `ResizableState`) | Best for 2–3 pane master/detail or sidebar/content layouts. |
| **IDE / multi-panel workspace** | `dock` (`DockArea`) | Use when users need draggable tabs, nested splits, and serializable layouts. |
| **Collapsible sections** | `accordion`, `collapsible`, `group_box`, `separator` | Prefer over custom expand/collapse state divs. |
| **Navigation** | `sidebar`, `tab`, `breadcrumb`, `pagination`, `toolbar`, `status_bar` | Standard desktop navigation chrome. |
| **Menus & commands** | `menu`, `native_menu`, `command`, `kbd` | `command` for searchable command palettes; `native_menu` for OS menu bars. |
| **Actions & buttons** | `button` (`Button`), `link` (`Link`), `clipboard` | Supports size tokens, variants, icons, and disabled states. |
| **Text entry & code** | `input` (`Input`, `InputState`, `Textarea`, `Editor`, `NumberInput`, `OtpInput`) | `Editor` uses `Rope` + `highlighter` for large code/spec documents. |
| **Selection controls** | `select`, `combobox`, `checkbox`, `radio`, `switch`, `slider`, `stepper`, `color_picker`, `time` (`date_picker`, `time_field`, `calendar`), `form` | Create stateful control entities once outside `render()`. |
| **Rich documents** | `text` (`TextView::markdown`, `TextView::html`, `TextViewState`) | Read-only rich Markdown/HTML rendering with selection support. |
| **Diff / patch viewing** | `diff` | Read-only virtualized diff display. |
| **Large lists & tables** | `table` (`Table`, `TableState`, `TableDelegate`), `virtual_list` (`v_virtual_list`, `h_virtual_list`), `list`, `searchable_list`, `tree` | Always virtualize unbounded or large datasets; `gpui::uniform_list` also works for simple uniform rows. |
| **Scrollbars** | `scroll` (`ScrollableElement`, `Scrollbar`, `ScrollableMask`) | Pair with `gpui::ScrollHandle` for moderate non-virtualized content. |
| **Data badges & summaries** | `badge`, `tag`, `avatar`, `description_list`, `chart`, `plot` | Use `description_list` for key-value metadata panels. |
| **Overlays & modals** | `dialog` (`Dialog`, `AlertDialog`), `sheet` (`Sheet`), `popover`, `tooltip`, `hover_card` | Open dialogs/sheets via `WindowExt`; guard initial focus with a one-time flag. |
| **Feedback & states** | `empty` (`Empty`), `alert` (`Alert`), `notification` (`Notification`), `skeleton` (`Skeleton`), `spinner` (`Spinner`), `progress` (`Progress`) | Cover Loading, Empty, Error, and Success states consistently. |
| **Theming** | `theme` (`Theme`, `ThemeColor`, `ActiveTheme`) | Access via `cx.theme()` rather than hardcoding colors. |

## 4. Verification

Before implementing a custom component, verify whether a module in the table above already covers the capability in your project's locked `gpui-component` version (`cargo doc --open -p gpui-component`).
