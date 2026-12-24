# HashiCorp Vault — Development Guidance

Cross-cutting engineering guidance for applications integrating with HashiCorp Vault (or OpenBao).

---

## 1. Authentication & Least Privilege

* **`[Mandatory]`** Never use root tokens or long-lived static admin tokens in application workloads. Authenticate services using workload-appropriate auth methods: **Kubernetes Auth**, **OIDC/JWT**, **AWS/GCP IAM**, or **AppRole** (with short-lived response-wrapped `secret_id`s).
* **`[Mandatory]`** Scope every service to a dedicated, least-privilege Vault policy granting only the exact secret paths and capabilities (`read`, `list` where needed) required by that service.
* **`[Recommended]`** Prefer **Vault Agent** / Kubernetes Vault Agent Injector (rendering secrets to tmpfs/memory-backed files or env injection) over embedding complex Vault auth/renewal state machines inside every microservice — unless the app needs dynamic on-demand API calls (e.g., Transit encrypt/decrypt or per-tenant dynamic credentials).

---

## 2. Dynamic Credentials, Leases & Rotation

* **`[Recommended]`** Prefer Vault's dynamic secrets engines (database credentials, PKI certificates, cloud STS tokens) over static KV secrets whenever supported by the backing system.
* **`[Mandatory]`** When consuming leased secrets directly via an SDK, implement proactive lease renewal before TTL expiration and graceful re-fetch/re-authentication on `403`/revocation — never assume a fetched credential lives forever.
* **`[Recommended]`** Use **KV v2** (`secret/data/...`) for static secrets so versions and accidental deletions are auditable and recoverable.

---

## 3. Secret Hygiene & Resilience

* **`[Mandatory]`** Never log Vault tokens, `secret_id`s, raw response payloads, or fetched secrets — wrap secret values in redacting types (`secrecy::SecretString` in Rust, `pydantic.SecretStr` in Python).
* **`[Mandatory]`** Always connect to Vault over verified TLS (`VAULT_CACERT` / system trust store); never disable TLS certificate verification outside ephemeral local dev containers.
* **`[Recommended]`** Configure explicit HTTP connect/read timeouts and bounded exponential backoff on Vault calls; fail fast on startup if required boot secrets cannot be loaded rather than running in a half-configured state.
