# Hexis Composable Engineering Bundles

This directory organizes Hexis engineering knowledge into **four composable layers**. Every leaf bundle uses the exact same Hexis directory format (`README.md`, `development-guidance.md`, `solution-catalogue.yml`, `artifacts/`), so any Hexis-compatible tool or agent can compose any combination without changing the bundle format.

## Layer Architecture

The collection is indexed by [manifest.yml](manifest.yml), and each bundle carries a self-describing `bundle.yml` declaring its `layer`, `requires`, `conflicts_with`, and `compatible_languages` so tooling can prevent invalid pairings (such as `python` + `gpui` or `gpui` + `egui`) while still allowing valid polyglot stacks (such as `python` + `fastapi` + `web-ui` + `vue3`).

```text
composable/
├── manifest.yml                 # Registry, layer order, compatibility rules, and starter presets
├── foundations/                 # Layer 1: Technology-independent principles
│   ├── engineering-foundations/ # Core software engineering, security, testing, human authority
│   └── ui-foundations/          # Shared UI principles, 5-state coverage, visual verification
├── languages/                   # Layer 2: Language & platform bases
│   ├── rust/                    # Idiomatic Rust core
│   ├── rust-ui/                 # Native Rust desktop UI base (toolkit-independent)
│   ├── python/                  # Idiomatic Python core (uv, typing, Ruff, pytest)
│   └── web-ui/                  # Standalone Node/TypeScript/browser web UI base
├── frameworks/                  # Layer 3: UI toolkits & web frameworks
│   ├── gpui/                    # GPUI + gpui-component (composes on rust + rust-ui)
│   ├── egui/                    # egui / eframe (composes on rust + rust-ui)
│   ├── fastapi/                 # FastAPI (composes on python)
│   ├── django/                  # Django (composes on python)
│   ├── vue3/                    # Vue 3 (composes on web-ui)
│   └── react/                   # React (composes on web-ui)
└── addons/                      # Layer 4: Cross-cutting infrastructure & data capabilities
    ├── vault/                   # HashiCorp Vault secrets & dynamic credentials
    ├── kafka/                   # Apache Kafka / Redpanda event streaming
    ├── clickhouse/              # ClickHouse analytical / OLAP storage
    └── mariadb/                 # MariaDB relational OLTP storage
```

## Example Composition Recipes

| Project Type | Bundles to Compose |
| :--- | :--- |
| **Native Rust GPUI Desktop App** | `foundations/engineering-foundations` + `foundations/ui-foundations` + `languages/rust` + `languages/rust-ui` + `frameworks/gpui` |
| **Native Rust egui Tool** | `foundations/engineering-foundations` + `foundations/ui-foundations` + `languages/rust` + `languages/rust-ui` + `frameworks/egui` |
| **FastAPI Streaming & Analytics Service** | `foundations/engineering-foundations` + `languages/python` + `frameworks/fastapi` + `addons/kafka` + `addons/clickhouse` + `addons/vault` |
| **Django Web Application** | `foundations/engineering-foundations` + `languages/python` + `frameworks/django` + `addons/mariadb` |
| **Standalone Node Basic UI** | `foundations/engineering-foundations` + `foundations/ui-foundations` + `languages/web-ui` |
| **Vue 3 SPA** | `foundations/engineering-foundations` + `foundations/ui-foundations` + `languages/web-ui` + `frameworks/vue3` |
| **React SPA** | `foundations/engineering-foundations` + `foundations/ui-foundations` + `languages/web-ui` + `frameworks/react` |
| **Rust Ingestion Worker** | `foundations/engineering-foundations` + `languages/rust` + `addons/kafka` + `addons/clickhouse` + `addons/vault` |

## Composition Rules

1. **No duplication across layers**: Higher layers (`frameworks/`, `addons/`) assume their parent layers (`foundations/`, `languages/`) are active and only specify delta guidance.
2. **Project isolation**: Project-specific overrides belong in `<project-repo>/context/` or project/work amendments — never silently mutate these reusable source bundles.
3. **Add-ons are stack-agnostic**: Bundles under `addons/` document universal operational/architectural invariants plus concise client/library trade-offs for the languages that commonly consume them (Rust, Python, Node/TS).
4. **Uniform normativity levels**: Every bundle distinguishes **`[Mandatory]`**, **`[Recommended]`**, **`[Investigate]`**, and **`[Context-dependent]`**.
