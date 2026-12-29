# Hexis Hands-On Quick Start (5-Minute Walkthrough)

Build a small project around a multilingual **Hello World API** and check the generated code with Hexis. You will create the following files and outputs.

- Hexis profiles & `.hexis.json` configuration
- A customized software library (excluding unused packages + adding an internal `local/random-language` library)
- A local guidance drop-in under `.hexis/development-guidance.d/`
- Compiled LLM instructions (`AGENTS.md`, `.claude/rules/hexis.md`, `.agents/rules/hexis.md`)
- A live security scan (`hexis_scan.py scan`) and a CycloneDX 1.5 SBOM (`hexis_scan.py sbom`)

Run the Bash blocks in order in one terminal. The Hexis steps use Python 3.11+ and standard shell tools. They write and scan the sample API source without installing its packages or starting a server. Running the API separately requires FastAPI and Uvicorn. The final third-party scanner commands are optional.

---

## 0. Set your Hexis path and create a demo project

Run this from the root of your `hexis` checkout:

```bash
export HEXIS_DIR="$(pwd)"
DEMO_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hexis-hello-api.XXXXXXXX")" || exit 1
export DEMO_DIR
cd "$DEMO_DIR" || exit 1
printf 'Demo project at %s\n' "$DEMO_DIR"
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
approved_package_or_implementation: "Internal i18n.random_language() helper using the keys in GREETINGS"
reference_example: "from app.i18n import random_language, greeting_for"
rules:
  - "Only return locales from the explicit SUPPORTED_LOCALES allowlist (en, de, fr, es, ja)."
  - "Use secrets.choice() or a seeded random.Random instance in tests for deterministic verification."
verification: "Verify supported languages, random selection when omitted and HTTP 400 for unsupported or empty lang"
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

The example excludes relational persistence. The `hexis_init.py --list` command lists groups and counts. To see individual IDs, run the following command before updating the configuration.

```bash
python3 -c 'import json, sys; print(*sorted(json.load(open(sys.argv[1]))["library"]), sep="\n")' "$HEXIS_DIR/hexis.json"
```

Replace the demo configuration with this selection.

```bash
cat > .hexis.json <<'EOF'
{
  "version": "0.3.2",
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
* **`[Mandatory]`** Accept an optional `?lang=<code>` query parameter validated against `SUPPORTED_LOCALES`; when omitted, pick a language via `local/random-language`. Return HTTP 400 for an unsupported or empty value.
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

You can inspect the instructions in any of the three agents. For a reproducible run, use the exact files below and keep agent edits for later.

---

## 5. Add the sample Hello World API & dependencies

Write the sample files. In a running service, `GET /hello?lang=de` returns `{"locale":"de","message":"Hallo, Welt!"}`. Omitting `lang` selects a random supported locale. Unknown or empty values produce HTTP 400.

```bash
mkdir -p app
cat > requirements.txt <<'EOF'
fastapi==0.115.6
uvicorn==0.34.0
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
    chosen = random_language() if locale is None else locale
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

Scan the sample. Expect eight active checks and zero findings. The file count depends on the contents of the directory.

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config
```

Write a sample with an intentional TLS error. The scanner reads this file as text. Do not execute it. Expect a finding on line 2 and scanner exit code 1.

```bash
printf 'import httpx\nhttpx.get("https://example.com", verify=False)\n' > app/debug_client.py

(
  rc=0
  result="$(python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config)" || rc=$?
  printf '%s\n' "$result"
  test "$rc" -eq 1 &&
    printf '%s\n' "$result" | grep -Fq 'app/debug_client.py:2 [ERROR] (python/no-tls-verify-false -> python/http-client)' ||
    { echo "Expected the TLS finding and exit 1, got exit $rc" >&2; exit 1; }
)
```

Notice it flags `app/debug_client.py:2 [ERROR] (python/no-tls-verify-false -> python/http-client)` with a concrete fix. Remove the bad file and verify it passes again:

```bash
rm app/debug_client.py

python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config
```

Generate a security review brief. It includes your local API contract, mandatory engineering constraints, static scan findings, and automatically discovered application files (`app/main.py` and `app/i18n.py`) while excluding generated Hexis context:

```bash
python3 "$HEXIS_DIR/implementations/python/hexis_scan.py" scan \
  --reference "$HEXIS_DIR/hexis.json" \
  --project . \
  --no-user-config \
  --format review-prompt \
  --output "$DEMO_DIR/security-review.md"

head -n 25 "$DEMO_DIR/security-review.md"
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

Expect two components, FastAPI and Uvicorn. With this requirements file Hexis inventories only the direct pins. It does not resolve transitive dependencies or check for known vulnerabilities. If you already have a compatible scanner installed, you can run one of these optional commands.

```bash
# osv-scanner --sbom=sbom.cdx.json
# trivy sbom sbom.cdx.json
# grype sbom:sbom.cdx.json
```

---

The generated files remain under the unique directory printed in step 0. Repeating the tutorial creates a new directory.

## Next Steps

- Agent setup details: [integrations/claude.md](integrations/claude.md), [integrations/codex.md](integrations/codex.md), [integrations/antigravity.md](integrations/antigravity.md)
- CI/CD SARIF + scheduled SBOM scanning: [integrations/security-scanning.md](integrations/security-scanning.md)
- Full software library reference: [library/README.md](library/README.md)
