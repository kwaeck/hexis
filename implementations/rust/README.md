# Hexis Extractor (Rust)

Standalone Rust CLI that resolves a `hexis.json` reference, user/project `.hexis.json` layers, `.hexis/library/` overlays, and `.hexis/*.d/` drop-ins into deterministic LLM instructions (`--mode full` or budget-enforced `--mode compact`).

## Build & Usage

```bash
# Compact mode (24 KiB default budget) with size diagnostics
cargo run --manifest-path implementations/rust/Cargo.toml -- \
  --reference hexis.json \
  --project examples/project \
  --no-user-config \
  --mode compact \
  --context-dir examples/project/.hexis/context \
  --stats

# Full mode (default) as JSON
cargo run --manifest-path implementations/rust/Cargo.toml -- \
  --reference hexis.json \
  --project examples/project \
  --no-user-config \
  --format json \
  --output /tmp/hexis-context.json
```
