# Vault Add-On — Artifacts

## Integration Checklist

1. **Auth method**: Kubernetes / OIDC / IAM / AppRole (never root token).
2. **Policy**: Dedicated least-privilege HCL policy scoped to exact KV v2 or dynamic engine paths.
3. **Delivery mode**:
   * **Sidecar / Agent** (default for static/boot secrets): Vault Agent renders to `tmpfs` (`0600`) and signals reload on rotation.
   * **Direct SDK** (for Transit crypto or on-demand dynamic leases): `vaultrs` + `secrecy` (Rust) or `hvac` + `SecretStr` (Python) with explicit TLS, timeouts, and lease renewal.
4. **Local testing**: Run ephemeral `vault server -dev` in Docker Compose; never point local dev or unit tests at production Vault.
