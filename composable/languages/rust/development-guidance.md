# Rust — Development Guidance

Rust-specific engineering practices designed to compose with `engineering-foundations`. Uses the same four normativity levels: `[Mandatory]`, `[Recommended]`, `[Investigate]`, and `[Context-dependent]`.

---

## 1. Cargo Projects, Workspaces & Module Organization

* **`[Recommended]`** Use a Cargo workspace (`[workspace]` with `resolver = "2"` or Edition 2024 default) once a project has multiple distinct binaries, a shared core library plus UI/CLI frontends, or crates with cleanly separable dependency graphs (for example, separating pure domain/storage crates from heavy UI or networking crates to keep compile times fast and tests headless).
* **`[Recommended]`** Centralize shared dependency versions, edition, and lint settings in `[workspace.dependencies]` and `[workspace.lints]` so member crates stay consistent without version drift.
* **`[Recommended]`** Prefer `foo.rs` + `foo/bar.rs` over `foo/mod.rs` for new modules (unless an existing codebase already standardizes on `mod.rs`). Avoid glob re-exports (`use foo::*;`) in production code outside prelude modules and tests.
* **`[Mandatory]`** Commit `Cargo.lock` for binary applications and workspaces containing deployable binaries; do not treat `Cargo.lock` as a substitute for sensible SemVer ranges in `Cargo.toml`.
* **`[Context-dependent]`** Single-crate projects do not need a workspace upfront. Splitting a small binary into five premature crates slows development without meaningful compile-time or architectural benefit.
* **Why it matters**: Workspace boundaries enforce unidirectional dependencies at compile time and dramatically reduce incremental rebuild times when UI or transport crates depend on a lean core crate.

---

## 2. Ownership, Borrowing & Appropriate Data Structures

* **`[Recommended]`** Design APIs to accept borrowed views when ownership is not required: `&str` instead of `&String`, `&[T]` instead of `&Vec<T>`, `&Path` instead of `&PathBuf`. Take owned values (`String`, `Vec<T>`, `PathBuf`) or `impl Into<...>` when the function genuinely needs to store or move the allocation.
* **`[Recommended]`** Make illegal states unrepresentable using enums, newtypes, and `Option`/`Result` rather than sentinel strings, magic integers, or parallel boolean flags.
* **`[Recommended]`** Choose data structures by access pattern:
  * `Vec<T>` as the default sequence (cache-friendly, lowest overhead).
  * `HashMap` / `HashSet` for unordered lookup; `BTreeMap` / `BTreeSet` when deterministic iteration order or range queries matter; `IndexMap` when insertion order must be preserved alongside $O(1)$ lookup.
  * `SmallVec` or `Arc<str>` / `CompactString` only when profiling or clear structural repetition justifies them.
* **`[Investigate]`** Pervasive `Rc<RefCell<T>>` or `Arc<Mutex<T>>` webs in non-UI domain logic. They often signal unclear ownership or an object-graph design imported from garbage-collected languages; prefer index/handle tables, message passing, or clear parent-child ownership.
* **Why it matters**: Idiomatic ownership lets the borrow checker eliminate whole classes of aliasing and lifetime bugs at compile time rather than deferring them to runtime panics or lock contention.

---

## 3. Error Handling & Propagation

* **`[Mandatory]`** Never use `.unwrap()` or `.expect()` on fallible runtime operations (I/O, parsing external data, network calls, user input, lock acquisition in fallible paths) in production code.
* **`[Recommended]`** Distinguish library/domain boundaries from application/binary boundaries (see [artifacts/error-handling-pattern.md](artifacts/error-handling-pattern.md)):
  * **Libraries & core domain crates**: Define structured error enums (commonly with `thiserror`) that preserve typed causes so callers can match on specific failure modes.
  * **Binaries, CLIs & top-level orchestration**: Use an ergonomic context-bearing error type (commonly `anyhow` or `eyre`) and attach `.with_context(|| ...)` at I/O and boundary crossings.
* **`[Recommended]`** Reserve `.expect("invariant: ...")` strictly for provable programmer invariants (e.g., compile-time constant regexes or mathematically guaranteed non-empty slices) and state *why* the invariant holds in the message.
* **`[Investigate]`** Catch-all `map_err(|e| e.to_string())` conversions across internal crate boundaries. Converting errors to `String` too early destroys typed error matching and causal chains.
* **When exceptions apply**: Test code (`#[cfg(test)]`) may freely use `.unwrap()` / `.expect()` for concise failure reporting.

---

## 4. Appropriate Use of Traits & Generics

* **`[Recommended]`** Use generics (`fn f<T: Trait>(x: &T)` or `impl Trait`) for static dispatch when types are known at compile time and zero-cost abstraction matters; use trait objects (`&dyn Trait`, `Box<dyn Trait>`, `Arc<dyn Trait>`) at plugin, heterogeneous-collection, or compile-time-firewall boundaries.
* **`[Recommended]`** Keep trait surfaces small and cohesive. Prefer standard traits (`Debug`, `Clone`, `PartialEq`, `Eq`, `Hash`, `Default`, `Display`, `From`/`TryFrom`, `AsRef`) where semantics match.
* **`[Investigate]`** Deep generic bounds propagated through many structs and modules for a trait that only has one production implementation. If the only goal is swapping an I/O boundary in tests, consider passing a concrete in-memory/tempdir implementation, an enum dispatch, or a narrow trait object instead of making half the codebase generic.
* **`[Context-dependent]`** Prefer `enum` dispatch over `dyn Trait` when the set of variants is closed and known within the crate — it avoids heap allocation, preserves exhaustiveness checking, and keeps match arms inspectable.

---

## 5. Async Programming & Concurrency

* **`[Mandatory]`** Never perform blocking filesystem I/O, synchronous network calls, long-running CPU loops, or `std::thread::sleep` directly on an async executor worker thread. Offload blocking work via the runtime's blocking pool (`tokio::task::spawn_blocking`, GPUI's `background_executor`, or a dedicated OS thread pool such as `rayon`).
* **`[Mandatory]`** Never hold a synchronous `std::sync::Mutex` or `parking_lot::Mutex` guard across an `.await` point. Either scope the lock tightly before awaiting, or use an async-aware primitive (`tokio::sync::Mutex`, channels, or actor-style message passing) only when the lock genuinely spans async work.
* **`[Recommended]`** Prefer structured concurrency and bounded channels (`mpsc::channel(capacity)`) over unbounded fire-and-forget tasks and unbounded queues. Unbounded channels hide backpressure failures until memory is exhausted.
* **`[Recommended]`** Design async operations to be cancellation-safe: dropping a future (for example inside `select!`) must not leave shared state partially mutated or leak resources.
* **`[Context-dependent]`** Do not add an async runtime (`tokio`, `smol`) to a synchronous CLI, batch processor, or CPU-bound library unless it actually performs concurrent I/O. Standard threads + `std::sync::mpsc` / `crossbeam-channel` / `rayon` are simpler, compile faster, and avoid async ecosystem complexity.

---

## 6. Resource & Subprocess Lifecycle Management

* **`[Mandatory]`** Always pass executable and arguments separately via `std::process::Command` / `tokio::process::Command` (`cmd.arg(...)`), never by interpolating untrusted values into `sh -c` or `cmd /C`.
* **`[Mandatory]`** Every spawned subprocess must have an explicit lifecycle: enforce timeouts where appropriate, drain/bound stdout and stderr to prevent pipe deadlocks or OOM, and ensure child processes are terminated and reaped on cancellation or parent drop (e.g., `kill_on_drop(true)` in Tokio, or explicit drop guards; see [artifacts/subprocess-and-async-lifecycle.md](artifacts/subprocess-and-async-lifecycle.md)).
* **`[Recommended]`** Use RAII drop guards for OS resources (temp directories via `tempfile`, file locks, child processes, background task handles) so cleanup executes on early `?` returns and unwinds.
* **`[Investigate]`** Detached background threads or tasks whose `JoinHandle` / `Task` is discarded without a shutdown or cancellation path.

---

## 7. Avoidance of Unnecessary Cloning & Allocation

* **`[Recommended]`** Understand why every `.clone()` exists. Cloning `Arc<T>`, `Rc<T>`, `SharedString`, or small `Copy`-like handles is cheap and idiomatic; cloning large `Vec`, `HashMap`, or `String` inside hot loops or per-frame render paths is a performance smell.
* **`[Recommended]`** Use `Cow<'a, str>` when a function usually borrows but occasionally allocates, `Vec::with_capacity` when collection size is known, and iterators instead of allocating intermediate `Vec`s in multi-step transformations.
* **`[Investigate]`** Repeated `.clone()` calls added solely to appease the borrow checker without examining whether borrowing, splitting struct fields, or passing indices would make ownership clearer.
* **`[Context-dependent]`** Outside hot paths (e.g., startup configuration, occasional UI button clicks, low-frequency CLI commands), a clean `.clone()` that avoids lifetime gymnastics is often the right readability trade-off.

---

## 8. Dependency Evaluation (Rust-Specific)

In addition to `engineering-foundations` dependency criteria:

* **`[Recommended]`** Disable unneeded default features (`default-features = false, features = [...]`) on large crates (`tokio`, `reqwest`, `serde`, `clap`) to minimize compile times, binary size, and transitive attack surface.
* **`[Recommended]`** Audit dependencies periodically with `cargo audit` (RustSec advisories) and `cargo deny` (licenses, duplicate versions, banned crates).
* **`[Investigate]`** Heavy proc-macro crates or crates with complex C/C++ `build.rs` toolchains (`openssl-sys`, `cmake`, `bindgen`) when pure-Rust alternatives (`rustls`, `rusqlite` with `bundled` if SQLite is required) offer simpler, reproducible cross-platform builds.
* **`[Context-dependent]`** Declare `rust-version` (MSRV) explicitly for published libraries; for internal applications, tracking current stable Rust via `rust-toolchain.toml` is usually preferable.

---

## 9. Testing, Formatting & Clippy

* **`[Mandatory]`** Format all Rust code with `cargo fmt` (`rustfmt`) and run `cargo clippy --all-targets` before considering a change ready.
* **`[Mandatory]`** Never silence Clippy warnings globally or scatter `#[allow(...)]` blindly. When a lint genuinely does not apply, prefer `#[expect(clippy::..., reason = "...")]` (or a localized `#[allow(...)]` with a brief comment on older toolchains) on the smallest possible item.
* **`[Recommended]`** Structure tests by scope:
  * Inline `#[cfg(test)] mod tests` for private unit logic and invariants.
  * `tests/*.rs` integration tests for public crate APIs, filesystem/DB round-trips, and CLI behavior.
  * Property tests (`proptest`) for parsers, encoders, and state machines; snapshot tests (`insta`) for structured text/formatted output where diffs are easier to review than hand-written assertions.
* **`[Recommended]`** Use `cargo-nextest` in larger workspaces for faster isolated test execution and clearer failure output.

---

## 10. Appropriate Use of `unsafe` Code

* **`[Mandatory]`** Default to safe Rust. Reach for `unsafe` only for FFI, low-level OS/hardware interaction, or a measured, profiled hot path where safe Rust cannot meet a concrete budget.
* **`[Mandatory]`** Every `unsafe` block must have an immediately preceding `// SAFETY: ...` comment proving why all soundness invariants are upheld, and every `unsafe fn` must document its `# Safety` contract in rustdoc.
* **`[Mandatory]`** Isolate `unsafe` inside the smallest possible private module behind a safe, audited abstraction; never leak raw pointers or unchecked invariants into general application code.
* **`[Recommended]`** Enable `#![forbid(unsafe_code)]` (or `[workspace.lints.rust] unsafe_code = "forbid"`) on crates that have no reason to use `unsafe`, and verify non-FFI `unsafe` code under **Miri** (`cargo +nightly miri test`) where feasible.

---

## 11. Cross-Platform Development

* **`[Mandatory]`** Use `std::path::{Path, PathBuf}` for filesystem paths — never concatenate paths with hardcoded `/` or `\` separators or assume all OS paths are valid UTF-8.
* **`[Recommended]`** Use platform-aware crates (`directories` for XDG/macOS/Windows config/cache/data dirs, `dunce` if canonicalized Windows UNC paths interact with external tools) rather than hardcoding `$HOME/.config` or `C:\Users`.
* **`[Recommended]`** Gate OS-specific code cleanly with `#[cfg(unix)]` / `#[cfg(windows)]` / `#[cfg(target_os = "...")]` inside dedicated platform submodules rather than scattering `#[cfg]` blocks throughout business logic.
* **`[Investigate]`** Assumptions about POSIX signals (`SIGTERM`/`SIGKILL`), case-sensitive filesystems, executable extensions (`.exe`), or line endings (`\n` vs `\r\n`) in tests and file parsers.

---

## 12. Performance Measurement & Profiling

* **`[Recommended]`** Benchmark with `criterion` or `divan` (using `std::hint::black_box`) and profile with real workloads using `samply`, `cargo-flamegraph` (`perf` / DTrace), or `dhat` for heap allocation profiling — always in `--release` (or a custom profiling profile with `debug = true` and `opt-level = 3`).
* **`[Mandatory]`** Never benchmark in `--debug` builds or draw performance conclusions from unoptimized code.
* **`[Context-dependent]`** Consider LTO (`lto = "thin"`) and `codegen-units = 1` in `[profile.release]` for shipped binaries when runtime speed or binary size matters, accepting longer release compile times.
