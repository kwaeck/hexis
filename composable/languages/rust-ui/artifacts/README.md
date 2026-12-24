# Rust UI — Artifacts

## Recommended Workspace Layout

```text
my-desktop-app/
├── Cargo.toml                 # [workspace] with shared [workspace.dependencies] and [workspace.lints]
└── crates/
    ├── app-core/              # Headless domain, storage, I/O, formatting (zero GUI deps)
    └── app-ui/                # Active toolkit shell (GPUI or egui), views, theming, shortcuts
```

Pair this base with a toolkit bundle under `../../frameworks/` (`gpui` or `egui`) for toolkit-specific reference implementations.
