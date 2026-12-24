# Dependency Evaluation Checklist

## 1. Purpose

Provide a fast, consistent filter before adding a third-party library or framework so teams reuse mature ecosystem solutions without accumulating unmaintained, bloated, or risky dependencies.

## 2. Behaviour & Constraints

* Complete this evaluation before introducing any new runtime dependency (excluding well-established entries already approved in active bundles).
* Do not add a second library for a capability already covered by an existing project dependency without a documented migration plan.

## 3. Evaluation Criteria

1. **Problem Fit**:
   * Does the standard library or an existing project dependency already solve this?
   * Is the problem complex enough (parsing, crypto, concurrency, UI primitives, protocol compliance) that a dependency is safer than a small local implementation?
2. **Maintenance & Ecosystem Health**:
   * Recent commits/releases or stable maturity (a finished, zero-bug library can be healthy even with few commits).
   * Clear issue triage, sensible versioning, and no unresolved critical security advisories.
3. **License & Legal Compatibility**:
   * Permissive or compatible license (e.g., MIT, Apache-2.0, BSD) aligned with project distribution requirements.
4. **Footprint & Operational Risk**:
   * Reasonable transitive dependency count and compile/install impact.
   * Cross-platform support matches target OSes and architectures (watch for fragile C/C++ build scripts or OS-specific assumptions).
5. **Containment & Exit Cost**:
   * If this library is abandoned or breaks in a future major release, how many modules must change?
   * For high-churn or vendor-specific packages, wrap usage behind a thin internal module.

## 4. Decision Outcomes

* **Adopt directly**: Mature, well-scoped, low exit cost (e.g., serialization, CLI parsing).
* **Adopt behind an adapter**: Useful but high churn or vendor-coupled (e.g., cloud SDKs, external API clients).
* **Build locally**: Trivial scope (< ~50–100 lines of straightforward, non-security-critical code) where a dependency adds more risk than value.
* **Reject**: Unmaintained, incompatible license, excessive transitive bloat, or unresolved security vulnerabilities.
