# Security Scanning & SBOM Workflows

`hexis_scan.py` is a zero-dependency developer CLI that reads your project's `.hexis.json` and `.hexis/` overlays to do two things:

1. **`scan`** — run stack-scoped static security & hygiene checks packaged inside `hexis.json` (plus optional `--checks-dir` and `.hexis/checks.d/*.yml` overrides), cite the exact Hexis rule violated, report active checks and inspected file counts, and optionally invoke installed ecosystem auditors (`cargo-audit`, `ruff --select S`, `pip-audit`, `npm audit`). An unexpectedly empty check set fails with exit code `2` unless `--allow-empty-checks` is passed.
2. **`sbom`** — generate a standard **CycloneDX 1.5 JSON SBOM** (`Cargo.lock`, `uv.lock`, `requirements*.txt`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock` Classic & Berry, `bun.lock`, and optional `--allow-bun-adapter` for legacy `bun.lockb`) with Package URLs (`purl`) and explicit per-manifest coverage reporting so *any* vulnerability scanner (OSV-Scanner, Trivy, Grype, Dependency-Track) works out of the box. Unsupported or malformed manifests fail strict CI by default (pass `--best-effort` to emit partial coverage with exit `0`).

---

## 1. Local Developer Commands

```bash
# Stack-aware security scan (human-readable)
python3 /path/to/hexis/implementations/python/hexis_scan.py scan \
  --reference /path/to/hexis/hexis.json \
  --project . \
  --no-user-config

# Include installed ecosystem auditors (cargo-audit, ruff -S, pip-audit, npm audit)
python3 /path/to/hexis/implementations/python/hexis_scan.py scan \
  --project . --run-auditors

# Generate a CycloneDX 1.5 SBOM
python3 /path/to/hexis/implementations/python/hexis_scan.py sbom \
  --project . \
  --no-user-config \
  --output sbom.cdx.json
```

### Pipe the SBOM into Any Vulnerability Scanner

```bash
# Google OSV-Scanner
osv-scanner --sbom=sbom.cdx.json

# Aqua Trivy
trivy sbom sbom.cdx.json

# Anchore Grype
grype sbom:sbom.cdx.json
```

---

## 2. Using `hexis-scan` Inside an LLM Workflow

The goal is readable, reproducible, clean, and secure code *while* developing with Claude Code, Codex, or Antigravity — not discovering issues weeks later.

### A. Make `hexis-scan` Part of the Agent's Verification Loop

Add a local drop-in file at `.hexis/development-guidance.d/20-security-verification.md` so every regenerated `AGENTS.md` / `.claude/rules/hexis.md` / `.agents/rules/hexis.md` instructs the agent to run the scanner before finishing a task:

```markdown
## Security Verification Before Completion

* **`[Mandatory]`** After editing code or dependencies, run `python3 /path/to/hexis/implementations/python/hexis_scan.py scan --project . --no-user-config` and resolve every `error` finding before reporting completion.
* **`[Recommended]`** Never suppress a finding with `hexis-ignore` without explaining the invariant in the same comment.
```

### B. Deep Semantic Security Review (`--format review-prompt`)

Static rules catch syntax sinks (`.innerHTML`, `shell=True`, hardcoded secrets), but LLMs excel at catching **logic and boundary bugs** (missing auth checks, IDOR, broken tenant isolation, CSRF gaps).

Generate a compact, stack-specific security review brief and feed it directly to your agent:

```bash
python3 /path/to/hexis/implementations/python/hexis_scan.py scan \
  --project . \
  --no-user-config \
  --format review-prompt \
  --output /tmp/security-review.md
```

Then ask Claude Code, Codex, or Antigravity:

> Read `/tmp/security-review.md` and audit the listed boundary files against every `[Mandatory]` constraint. Report only concrete, reproducible issues with file paths, line numbers, and minimal fixes.

---

## 3. Local Custom Checks & Suppressions

Add project- or org-specific rules in `.hexis/checks.d/*.yml` (same schema as `checks/*.yml`):

```yaml
checks:
  - id: "local/no-openssl-sys"
    profiles: ["rust"]
    severity: "error"
    hexis_rule: "rust/http-client-networking"
    kind: "manifest_forbid"
    globs: ["Cargo.toml"]
    packages: ["openssl", "openssl-sys"]
    message: "OpenSSL crate declared; this project standardizes on rustls-tls."
    remediation: "Use reqwest with default-features = false and features = [\"rustls-tls\"]."
```

- **Disable an upstream check**: add an entry in `.hexis/checks.d/` with the same `id` and `disabled: true`.
- **Suppress one vetted line**: append `# hexis-ignore: <check-id>` (Python/YAML) or `// hexis-ignore: <check-id>` (Rust/TS/JS) with a short reason.

---

## 4. Periodic & Pull-Request CI Pipeline (GitHub Actions)

Run `hexis-scan` on every PR and on a nightly/weekly schedule (to catch newly disclosed CVEs via the CycloneDX SBOM):

```yaml
name: Hexis Security & SBOM

on:
  pull_request:
  schedule:
    - cron: "0 6 * * 1" # Weekly Monday 06:00 UTC

permissions:
  contents: read
  security-events: write

jobs:
  hexis-security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Install uv
        uses: astral-sh/setup-uv@v5

      - name: Run Hexis static security scan (SARIF)
        # Pin to a published release tag (or commit SHA) on https://github.com/kwaeck/hexis
        env:
          HEXIS_REF: "v0.4.0"
        run: |
          uvx --from "git+https://github.com/kwaeck/hexis@${HEXIS_REF}" hexis scan \
            --project . \
            --no-user-config \
            --format sarif \
            --output hexis-scan.sarif

      - name: Upload SARIF to GitHub Code Scanning
        if: always()
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: hexis-scan.sarif

      - name: Generate CycloneDX 1.5 SBOM
        env:
          HEXIS_REF: "v0.4.0"
        run: |
          uvx --from "git+https://github.com/kwaeck/hexis@${HEXIS_REF}" hexis sbom \
            --project . \
            --no-user-config \
            --output sbom.cdx.json

      - name: Scan SBOM for CVEs with Trivy
        uses: aquasecurity/trivy-action@master
        with:
          scan-type: sbom
          scan-ref: sbom.cdx.json
          severity: HIGH,CRITICAL
          exit-code: "1"
```
