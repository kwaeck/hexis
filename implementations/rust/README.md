# Hexis Extractor (Rust)

Standalone Rust CLI that resolves a `hexis.json` reference, user/project `.hexis.json` layers, enabled `library-available/` entries, and `.hexis/*.d/` drop-ins into deterministic LLM instructions.

## Build & Usage

```bash
cargo run --manifest-path implementations/rust/Cargo.toml -- \
  --reference hexis.json \
  --project examples/project \
  --no-user-config
```

Emit structured JSON or write directly to a file:

```bash
cargo run --manifest-path implementations/rust/Cargo.toml -- \
  --reference hexis.json \
  --project examples/project \
  --format json \
  --output /tmp/hexis-context.json
```
