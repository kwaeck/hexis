# Hexis CLI Tools (Python)

Standalone, zero-dependency Python 3.10+ scripts for initializing a Hexis project and compiling deterministic LLM instructions.

## 1. Interactive Initializer (`hexis_init.py`)

Pick a preset or choose foundations, languages, frameworks, add-ons, and software library entries to scaffold `.hexis.json`, `.hexis/`, and your agent instruction file(s):

```bash
# Interactive wizard
python3 implementations/python/hexis_init.py --project /path/to/your-repo

# List all presets and bundles
python3 implementations/python/hexis_init.py --list

# Non-interactive preset setup with library selectors
python3 implementations/python/hexis_init.py \
  --project /path/to/your-repo \
  --preset fastapi-vue3-fullstack \
  --library "python/*,fastapi/*,vue3/*,common/postgres,common/otel-logging,local/*" \
  --target all
```

## 2. Instruction Extractor (`hexis_extract.py`)

Resolves a `hexis.json` reference, user/project `.hexis.json` layers, enabled `library-available/` entries, and `.hexis/*.d/` drop-ins into Markdown or JSON:

```bash
python3 implementations/python/hexis_extract.py \
  --reference hexis.json \
  --project examples/project \
  --no-user-config
```

Write directly to a file or emit structured JSON:

```bash
python3 implementations/python/hexis_extract.py \
  --project examples/project \
  --format json \
  --output /tmp/hexis-context.json
```

## 3. Security Scanner & SBOM Generator (`hexis_scan.py`)

Runs stack-aware security checks (from `checks/*.yml` + `.hexis/checks.d/*.yml`), emits `text`, `json`, `sarif`, or an LLM `review-prompt`, and generates CycloneDX 1.5 JSON SBOMs (`Cargo.lock`, `uv.lock`, `requirements*.txt`, `package-lock.json`):

```bash
python3 implementations/python/hexis_scan.py scan --project examples/project --no-user-config
python3 implementations/python/hexis_scan.py scan --project examples/project --no-user-config --format review-prompt
python3 implementations/python/hexis_scan.py sbom --project implementations/rust --no-user-config --output /tmp/sbom.cdx.json
```

See [integrations/security-scanning.md](../../integrations/security-scanning.md) for LLM and CI/CD workflows.
