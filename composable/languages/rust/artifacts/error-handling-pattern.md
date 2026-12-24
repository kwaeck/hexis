# Rust Error Handling Pattern (Library vs Application Boundary)

## 1. Purpose

Keep internal domain/library errors structured and matchable while keeping application/CLI orchestration readable and rich in diagnostic context, without losing causal chains.

## 2. Behaviour & Constraints

* Library and core domain crates expose typed error enums implementing `std::error::Error + Send + Sync + 'static`.
* Application entry points, CLI handlers, and top-level orchestration attach operational context (`.with_context(...)`) at boundary crossings.
* Never convert errors to plain `String` inside library crates when callers may need to distinguish failure causes (e.g., "not found" vs "permission denied" vs "invalid format").
* Never include secrets or credentials in error messages.

## 3. Approved Implementation

### Core / Library Crate (`thiserror`)

```rust
use std::path::PathBuf;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum ConfigError {
    #[error("configuration file not found at {path}")]
    NotFound { path: PathBuf },

    #[error("failed to read configuration file {path}")]
    Io {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },

    #[error("invalid configuration syntax in {path}")]
    Parse {
        path: PathBuf,
        #[source]
        source: toml::de::Error,
    },
}

pub fn load_config(path: &std::path::Path) -> Result<AppConfig, ConfigError> {
    let raw = std::fs::read_to_string(path).map_err(|source| {
        if source.kind() == std::io::ErrorKind::NotFound {
            ConfigError::NotFound { path: path.to_path_buf() }
        } else {
            ConfigError::Io { path: path.to_path_buf(), source }
        }
    })?;

    toml::from_str(&raw).map_err(|source| ConfigError::Parse {
        path: path.to_path_buf(),
        source,
    })
}
```

### Application / CLI Boundary (`anyhow`)

```rust
use anyhow::{Context, Result};
use std::path::Path;

pub fn bootstrap_app(config_path: &Path) -> Result<AppConfig> {
    match load_config(config_path) {
        Ok(cfg) => Ok(cfg),
        Err(ConfigError::NotFound { .. }) => Ok(AppConfig::default()),
        Err(err) => Err(err).with_context(|| {
            format!("unable to initialize application from {}", config_path.display())
        }),
    }
}
```

## 4. Tests & Verification

* Write unit tests matching on specific `ConfigError` variants (e.g., `matches!(err, ConfigError::NotFound { .. })`) rather than asserting fragile full error strings.
* Verify with `cargo test` and `cargo clippy --all-targets`.

## 5. Known Limitations

* Large unified error enums can bloat `Result<T, E>` stack size if variants hold large structs; box oversized error payloads (`Box<InnerError>`) when `clippy::result_large_err` fires.
