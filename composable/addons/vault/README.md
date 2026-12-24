# HashiCorp Vault — Hexis Add-On Bundle

* **Bundle ID**: `vault`
* **Layer**: `addons/`
* **Version**: `1.0.0`
* **Scope**: Cross-cutting secrets management, dynamic credentials, transit encryption, and token/lease lifecycle engineering with **HashiCorp Vault** (or OpenBao).
* **Composition**: Composes with any language or framework bundle (`rust`, `python`, `fastapi`, `django`, `web-ui`, etc.) on top of [engineering-foundations](../../foundations/engineering-foundations/README.md).

## Contents

* [development-guidance.md](development-guidance.md): Auth methods, least-privilege policies, lease renewal, secret redaction, and failure handling.
* [solution-catalogue.yml](solution-catalogue.yml): Vault integration patterns and language-specific clients (Rust `vaultrs`, Python `hvac`, Vault Agent).
* [artifacts/README.md](artifacts/README.md): Auth & lease-lifecycle reference checklist.
