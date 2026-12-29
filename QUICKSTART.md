# Hexis Hands-On Quick Start (5-Minute Walkthrough)

This walkthrough takes you from an empty directory to a working **Hello World i18n API** with:
- Hexis profiles & `.hexis.json` configuration
- A customized software library (excluding unused packages + adding an internal `local/random-language` library)
- A local guidance drop-in under `.hexis/development-guidance.d/`
- Compiled LLM instructions (`AGENTS.md`, `.claude/rules/hexis.md`, `.agents/rules/hexis.md`)
- A live security scan (`hexis_scan.py scan`) and a CycloneDX 1.5 SBOM (`hexis_scan.py sbom`)

Everything below is copy-pasteable and uses only stock `python3` (3.11+).

---

## 0. Set your Hexis path and create a demo project

Run this from the root of your `hexis` checkout:

```bash
export HEXIS_DIR="$(pwd)"
export DEMO_DIR="/tmp/hexis-hello-api"
rm -rf "$DEMO_DIR" && mkdir -p "$DEMO_DIR"
cd "$DEMO_DIR"
```

---

## 1. Initialize Hexis for a Python FastAPI service

Start from the `python-fastapi-service` preset and generate instruction files for Claude Code, Codex, and Antigravity:

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_init.py" \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --preset python-fastapi-service \
  --target all
```

Inspect what was created:

```bash
cat .hexis.json
ls -la .hexis/
```

You now have `.hexis.json`, the `.hexis/` drop-in directories (`library/local/`, `development-guidance.d/`, `artifacts.d/`), and generated `AGENTS.md`, `.claude/rules/hexis.md`, and `.agents/rules/hexis.md`.

---

## 2. Customize the software library (exclude, override, and add a local entry)

Our tiny Hello World API doesn't need a relational database, and it uses an internal `random_language()` helper for i18n greeting selection.

### A. Add an internal/local library entry

Create `.hexis/library/local/random-language.yml`:

```bash
cat > .hexis/library/local/random-language.yml <<'EOF'
id: "local/random-language"
capability: "Localized Greeting & Random Language Selection"
status: "Mandatory"
approved_package_or_implementation: "Internal i18n.random_language() helper backed by Babel locale codes"
reference_example: "from app.i18n import random_language, greeting_for"
rules:
  - "Only return locales from the explicit SUPPORTED_LOCALES allowlist (en, de, fr, es, ja)."
  - "Use secrets.choice() or a seeded random.Random instance in tests for deterministic verification."
verification: "Unit tests covering allowlist membership and fallback to 'en' on unknown locale"
exceptions: "None"
EOF
```

### B. Override an upstream library entry

To tighten an upstream rule (for example, `python/http-client`), place a file at the **same relative path** under `.hexis/library/`:

```bash
mkdir -p .hexis/library/python
cat > .hexis/library/python/http-client.yml <<'EOF'
id: "python/http-client"
capability: "HTTP Client"
status: "Mandatory"
approved_package_or_implementation: "httpx.AsyncClient with explicit 5s timeout and TLS verification enabled"
reference_example: "httpx.AsyncClient(timeout=httpx.Timeout(5.0))"
rules:
  - "Never pass verify=False or omit explicit timeouts."
verification: "Unit test asserting timeout configuration"
exceptions: "None"
EOF
```

### C. Exclude unused upstream entries in `.hexis.json`

Update `.hexis.json` to drop database/migration recommendations we don't use (you can list all library IDs with `hexis_init.py --list`):

```bash
cat > .hexis.json <<'EOF'
{
  "version": "0.3.1",
  "profiles": ["general", "python", "fastapi"],
  "library": [
    "engineering-foundations/*",
    "python/*",
    "fastapi/*",
    "!fastapi/relational-persistence-migrations",
    "local/*"
  ]
}
EOF
```

---

## 3. Add a local development-guidance drop-in

Drop a Markdown file into `.hexis/development-guidance.d/` with project-specific rules (loaded in lexical order):

```bash
cat > .hexis/development-guidance.d/10-hello-i18n.md <<'EOF'
## Hello World i18n API Contract

* **`[Mandatory]`** Expose `GET /hello` returning JSON `{"locale": "<code>", "message": "<greeting>"}`.
* **`[Mandatory]`** Accept an optional `?lang=<code>` query parameter validated against `SUPPORTED_LOCALES`; when omitted, pick a language via `local/random-language`.
EOF
```

---

## 4. Recompile the LLM instructions

Re-run `hexis_init.py --regenerate` to refresh `AGENTS.md`, `.claude/rules/hexis.md`, `.agents/rules/hexis.md`, and `.hexis/context/` without touching your `.hexis.json` or any handwritten notes outside the managed block:

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_init.py" \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --regenerate \
  --target all

grep -E "local/random-language|python/http-client|Hello World i18n" AGENTS.md
```

At this point, you can open Claude Code, Codex, or Antigravity in `$DEMO_DIR` and ask it to implement the API according to `AGENTS.md`.

---

## 5. Add the sample Hello World API & dependencies

Create a minimal `requirements.txt` and `app/` package (including `random_language()`):

```bash
mkdir -p app
cat > requirements.txt <<'EOF'
fastapi==0.115.6
uvicorn==0.34.0
babel==2.16.0
EOF

cat > app/i18n.py <<'EOF'
from __future__ import annotations
import secrets

GREETINGS: dict[str, str] = {
    "en": "Hello, world!",
    "de": "Hallo, Welt!",
    "fr": "Bonjour, le monde !",
    "es": "¡Hola, mundo!",
    "ja": "こんにちは、世界！",
}
SUPPORTED_LOCALES = tuple(GREETINGS.keys())


def random_language() -> str:
    return secrets.choice(SUPPORTED_LOCALES)


def greeting_for(locale: str | None = None) -> dict[str, str]:
    chosen = locale if locale in GREETINGS else random_language()
    return {"locale": chosen, "message": GREETINGS[chosen]}
EOF

cat > app/main.py <<'EOF'
from __future__ import annotations
from fastapi import FastAPI, HTTPException
from app.i18n import SUPPORTED_LOCALES, greeting_for

app = FastAPI(title="Hexis Hello i18n API")


@app.get("/hello")
def hello(lang: str | None = None) -> dict[str, str]:
    if lang is not None and lang not in SUPPORTED_LOCALES:
        raise HTTPException(status_code=400, detail="Unsupported locale")
    return greeting_for(lang)
EOF
```

---

## 6. Run the Hexis security scan (see it catch a bug, then fix it)

First, run the scan on the clean code:

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config
```

Now introduce a deliberate bug (`verify=False` in an HTTP call) and re-run:

```bash
printf 'import httpx\nhttpx.get("https://example.com", verify=False)\n' > app/debug_client.py

python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config || true
```

Notice it flags `app/debug_client.py:2 [ERROR] (python/no-tls-verify-false -> python/http-client)` with a concrete fix. Remove the bad file and verify it passes again:

```bash
rm app/debug_client.py

python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config
```

Generate a focused security-review brief to hand to your LLM before opening a PR:

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config \
  --format review-prompt \
  --output /tmp/security-review.md

head -n 25 /tmp/security-review.md
```

---

## 7. Generate a CycloneDX 1.5 SBOM

Produce a standard CycloneDX SBOM from `requirements.txt` (also supports `Cargo.lock`, `uv.lock`, and `package-lock.json`):

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" sbom \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config \
  --output sbom.cdx.json

cat sbom.cdx.json
```

You can now feed `sbom.cdx.json` directly into any downstream vulnerability scanner:

```bash
# osv-scanner --sbom=sbom.cdx.json
# trivy sbom sbom.cdx.json
# grype sbom:sbom.cdx.json
```

---

## Next Steps

- Agent setup details: [integrations/claude.md](integrations/claude.md), [integrations/codex.md](integrations/codex.md), [integrations/antigravity.md](integrations/antigravity.md)
- CI/CD SARIF + scheduled SBOM scanning: [integrations/security-scanning.md](integrations/security-scanning.md)
- Full software library reference: [library/README.md](library/README.md)
