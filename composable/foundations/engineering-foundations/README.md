# Engineering Foundations — Hexis Bundle

* **Bundle ID**: `engineering-foundations`
* **Version**: `1.0.0`
* **Scope**: Technology-independent software engineering principles, architectural discipline, quality heuristics, security fundamentals, and human-agent collaboration boundaries.
* **Composition**: Intended as the base layer for any project. Technology-specific bundles (`rust`, `gpui`, etc.) assume these principles are active and add only technology-specific guidance.

## Contents

* [development-guidance.md](development-guidance.md): Core engineering principles distinguishing mandatory constraints, recommended practices, investigation triggers, and context-dependent decisions.
* [solution-catalogue.yml](solution-catalogue.yml): Technology-independent engineering practices and cross-cutting solutions (ADRs, structured observability, secret management, dependency auditing, deliberate debt tracking, and verification strategies).
* [artifacts/README.md](artifacts/README.md): Reusable templates and checklists:
  * [architecture-decision-record.md](artifacts/architecture-decision-record.md) — Lightweight ADR and deliberate technical debt record format.
  * [dependency-evaluation-checklist.md](artifacts/dependency-evaluation-checklist.md) — Practical build-vs-buy and third-party dependency evaluation checklist.

## Using & Customizing This Bundle

1. Enable this bundle as the foundational layer in your Hexis context configuration.
2. Pair it with one or more technology-specific bundles (such as `rust` or `gpui`) and any organization-specific bundles.
3. For project-specific overrides, materialize or amend `<project-repo>/context/` rather than editing this source bundle directly.
