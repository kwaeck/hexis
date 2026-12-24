# Rust UI — Development Guidance

Toolkit-independent engineering practices for native Rust desktop UI applications. Assumes `engineering-foundations`, `ui-foundations`, and `rust` are active; pair with `frameworks/gpui` or `frameworks/egui` for toolkit-specific APIs.

---

## 1. Headless Core vs UI Shell Separation

* **`[Recommended]`** Structure non-trivial Rust desktop apps as a Cargo workspace separating at least two crates:
  * **`<app>-core`**: Pure domain models, persistence, file/subprocess/network I/O, state transitions, and formatting — zero dependency on any GUI crate.
  * **`<app>-ui` / `<app>`**: Thin presentation, layout, focus/shortcuts, and async task bridging onto the UI toolkit.
* **Why it matters**: Core tests run fast and headless in CI without a GPU or display server, incremental rebuilds stay fast when iterating on UI code, and domain logic stays decoupled from toolkit churn.

---

## 2. UI Thread Responsiveness & Frame Budget

* **`[Mandatory]`** Never run blocking filesystem I/O, SQLite/DB queries, network requests, subprocess execution, or heavy CPU parsing on the UI event-loop thread.
* **`[Recommended]`** Design around a ~16 ms (60 Hz) or ~8 ms (120 Hz) frame budget: offload work to background threads/executors, stream or deliver results back via toolkit-safe channels/executors, and cancel stale in-flight requests when user input supersedes them (e.g., search-as-you-type).
* **`[Mandatory]`** Always virtualize unbounded lists, tables, and log streams rather than building thousands of UI nodes every frame.

---

## 3. Native Desktop Conventions & Cross-Platform Hygiene

* **`[Recommended]`** Use platform-standard primary modifier keys (`Cmd` on macOS, `Ctrl` on Linux/Windows) for standard desktop shortcuts (Copy, Paste, Save, Find, Command Palette, Close).
* **`[Recommended]`** Persist window geometry and user preferences via `directories` (`ProjectDirs`) and clamp restored window bounds to currently connected monitors so windows are never stranded off-screen.
* **`[Recommended]`** Handle window close requests cleanly when unsaved state exists, and account for macOS (Metal/AppKit), Linux (Wayland/X11 + Vulkan/wgpu), and Windows (DirectX/wgpu) differences in window chrome, system fonts, and HiDPI fractional scaling.

---

## 4. Desktop UI Verification

* **`[Recommended]`** Verify in three layers:
  1. Fast headless `cargo test` against `<app>-core`.
  2. Toolkit-provided headless/harness UI tests for state wiring, focus, and actions.
  3. Live rendered walkthrough across light/dark themes, narrow/wide window resizing, keyboard navigation, and error/empty states.
