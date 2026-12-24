# Subprocess & Async Lifecycle Management Pattern

## 1. Purpose

Prevent zombie child processes, command injection, pipe deadlocks, unbounded memory growth, and async executor starvation when running external tools or blocking operations in Rust.

## 2. Behaviour & Constraints

* Pass arguments via `.arg(...)` / `.args(...)` — never interpolate untrusted input into a shell string.
* Enforce an explicit timeout on external commands that may hang.
* Bound captured stdout/stderr size so a misbehaving child cannot exhaust process memory.
* Guarantee child termination on cancellation or timeout (`kill_on_drop(true)` in Tokio, or explicit drop guard in synchronous code).
* Never run synchronous blocking I/O or CPU-heavy loops on an async executor thread.

## 3. Approved Implementation

### Async Subprocess with Timeout, `kill_on_drop`, and Bounded Output (Tokio)

```rust
use std::path::Path;
use std::process::Stdio;
use std::time::Duration;
use tokio::io::{AsyncRead, AsyncReadExt};
use tokio::process::Command;

pub struct CommandOutput {
    pub exit_code: Option<i32>,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub truncated: bool,
}

async fn read_bounded<R: AsyncRead + Unpin>(
    reader: &mut R,
    max_bytes: usize,
) -> std::io::Result<(Vec<u8>, bool)> {
    let mut buf = Vec::new();
    let mut limited = reader.take((max_bytes + 1) as u64);
    limited.read_to_end(&mut buf).await?;
    let truncated = buf.len() > max_bytes;
    if truncated {
        buf.truncate(max_bytes);
    }
    Ok((buf, truncated))
}

pub async fn run_command_bounded(
    program: &str,
    args: &[&str],
    cwd: &Path,
    timeout: Duration,
    max_output_bytes: usize,
) -> anyhow::Result<CommandOutput> {
    let mut child = Command::new(program)
        .args(args)
        .current_dir(cwd)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true)
        .spawn()?;

    let mut stdout = child.stdout.take().expect("stdout piped");
    let mut stderr = child.stderr.take().expect("stderr piped");

    let run = async {
        let (out_res, err_res, status_res) = tokio::join!(
            read_bounded(&mut stdout, max_output_bytes),
            read_bounded(&mut stderr, max_output_bytes),
            child.wait(),
        );
        let (out_bytes, out_trunc) = out_res?;
        let (err_bytes, err_trunc) = err_res?;
        let status = status_res?;
        Ok::<_, std::io::Error>(CommandOutput {
            exit_code: status.code(),
            stdout: out_bytes,
            stderr: err_bytes,
            truncated: out_trunc || err_trunc,
        })
    };

    match tokio::time::timeout(timeout, run).await {
        Ok(res) => Ok(res?),
        Err(_) => {
            // Best-effort kill and reap before returning timeout error.
            let _ = child.start_kill();
            let _ = child.wait().await;
            anyhow::bail!("command `{program}` timed out after {timeout:?}");
        }
    }
}
```

### Isolating Blocking Work on an Async Runtime

```rust
let parsed = tokio::task::spawn_blocking(move || parse_large_archive(&path)).await??;
```

## 4. Tests & Verification

* Test non-zero exit codes, arguments containing spaces/metacharacters (`;`, `$()`, quotes), output exceeding `max_output_bytes`, and timeout termination.
* Verify no orphaned child processes remain after timeout tests.

## 5. Known Limitations

* `kill_on_drop(true)` sends a termination signal to the direct child process, not necessarily grandchildren spawned by that child. If spawning process trees (e.g., build tools or test runners), use process groups (`setsid`/`setpgid` on Unix, Job Objects on Windows) to terminate the entire tree cleanly.
