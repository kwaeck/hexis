# GPUI Application Shell, Entity Lifecycle & Async Pattern

## 1. Purpose

Provide a verified, reusable baseline for initializing a GPUI + `gpui-component` window, managing `Entity` state and `Subscription` lifetimes, running off-UI background work safely, and avoiding common pitfalls with `WindowExt::open_dialog` / `open_sheet`.

## 2. Behaviour & Constraints

* Call `gpui_component::init(cx)` before opening any window.
* Wrap the window's primary view inside `gpui_component::Root::new(view, window, cx)`.
* Store all `Subscription` values and cancellable `Task<()>` handles on the owning entity.
* Create persistent entities (`InputState`, child views) *before* calling `window.open_dialog` / `window.open_sheet`, never inside the builder closure.
* Guard initial focus inside `open_dialog` with a one-time `Cell<bool>` so rebuilds do not steal focus.

## 3. Approved Implementation

### Application Bootstrap & `Root` Wrapping

```rust
use gpui::*;
use gpui_component::Root;

fn main() {
    Application::new().run(|cx: &mut App| {
        // Mandatory: initialize gpui-component theme, overlays, inputs, tables, etc.
        gpui_component::init(cx);

        cx.spawn(async move |cx| {
            cx.open_window(WindowOptions::default(), |window, cx| {
                let workspace = cx.new(|cx| WorkspaceView::new(window, cx));
                // Mandatory: wrap root view in Root for overlays and theme context.
                cx.new(|cx| Root::new(workspace, window, cx))
            })?;
            Ok::<_, anyhow::Error>(())
        })
        .detach();
    });
}
```

### Entity State, `Subscription` Ownership & Cancellable Background Work

```rust
use gpui::*;
use gpui_component::{ActiveTheme as _, StyledExt as _, v_flex};
use gpui_component::alert::Alert;
use gpui_component::empty::{Empty, EmptyContent, EmptyHeader};
use gpui_component::spinner::Spinner;

enum LoadState {
    Loading,
    Empty,
    Ready(Vec<String>),
    Failed(String),
}

pub struct WorkspaceView {
    focus_handle: FocusHandle,
    state: LoadState,
    // Storing the Task cancels any prior in-flight load when replaced or dropped.
    load_task: Option<Task<()>>,
    // Subscriptions must be retained on the entity or they unsubscribe immediately.
    _subscriptions: Vec<Subscription>,
}

impl WorkspaceView {
    pub fn new(_window: &mut Window, cx: &mut Context<Self>) -> Self {
        let mut view = Self {
            focus_handle: cx.focus_handle(),
            state: LoadState::Loading,
            load_task: None,
            _subscriptions: Vec::new(),
        };
        view.reload(cx);
        view
    }

    pub fn reload(&mut self, cx: &mut Context<Self>) {
        self.state = LoadState::Loading;
        cx.notify();

        let bg = cx.background_executor().clone();
        self.load_task = Some(cx.spawn(async move |this: WeakEntity<Self>, cx| {
            // Run blocking I/O or heavy work off the UI thread.
            let result: Result<Vec<String>, String> = bg
                .spawn(async move {
                    // Replace with real headless core call.
                    Ok(vec!["Item A".into(), "Item B".into()])
                })
                .await;

            // Marshal result safely back to the UI entity via WeakEntity.
            let _ = this.update(cx, |view, cx| {
                view.state = match result {
                    Ok(items) if items.is_empty() => LoadState::Empty,
                    Ok(items) => LoadState::Ready(items),
                    Err(msg) => LoadState::Failed(msg),
                };
                cx.notify();
            });
        }));
    }
}

impl Focusable for WorkspaceView {
    fn focus_handle(&self, _cx: &App) -> FocusHandle {
        self.focus_handle.clone()
    }
}

impl Render for WorkspaceView {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let theme = cx.theme();

        v_flex()
            .size_full()
            .min_h_0()
            .bg(theme.background)
            .text_color(theme.foreground)
            .track_focus(&self.focus_handle)
            .p_4()
            .gap_3()
            .child(match &self.state {
                LoadState::Loading => Spinner::new().into_any_element(),
                LoadState::Empty => Empty::new()
                    .header(EmptyHeader::new().child("No items yet"))
                    .content(EmptyContent::new().child("Create or import an item to get started."))
                    .into_any_element(),
                LoadState::Failed(err) => Alert::error("load-error", err.clone()).into_any_element(),
                LoadState::Ready(items) => v_flex()
                    .flex_1()
                    .min_h_0()
                    .gap_2()
                    .children(items.iter().cloned())
                    .into_any_element(),
            })
    }
}
```

### Safe `WindowExt::open_dialog` Pattern (Persistent Entity + One-Time Focus)

```rust
use std::cell::Cell;
use gpui::*;
use gpui_component::WindowExt as _;
use gpui_component::input::{Input, InputState};

pub fn open_rename_dialog(window: &mut Window, cx: &mut App) {
    // Create persistent InputState BEFORE opening the dialog.
    let input = cx.new(|cx| InputState::new(window, cx).placeholder("New name"));
    let initial_focus = Cell::new(true);

    window.open_dialog(cx, move |dialog, window, cx| {
        if initial_focus.replace(false) {
            input.focus_handle(cx).focus(window, cx);
        }
        dialog
            .title("Rename Item")
            .child(Input::new(&input))
    });
}
```

## 4. Tests & Verification

* Verify `WorkspaceView::reload` state transitions and cancellation with `#[gpui::test]` and `TestAppContext`.
* Verify `cargo clippy --all-targets` passes cleanly.

## 5. Known Limitations

* Exact builder method names on specific `gpui-component` widgets (e.g., `Alert`, `EmptyHeader`) can evolve across minor releases; always check the locked version's docs or source when upgrading.
