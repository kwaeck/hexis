# Architecture Decision Record (ADR) & Deliberate Debt Template

## 1. Purpose

Preserve the reasoning behind significant architectural decisions and deliberate technical debt so future engineers and AI agents understand *why* the system is shaped the way it is and *when* a decision should be revisited.

## 2. Behaviour & Constraints

* Keep records short (typically under one page).
* Write them when a decision is non-obvious, costly to reverse, or introduces deliberate technical debt.
* Treat accepted ADRs as immutable history; when a decision changes, create a new ADR that supersedes the old one.
* Human approval is required to accept or supersede an ADR.

## 3. Approved Implementation (Template)

```markdown
# ADR-NNN: <Short Decision Title>

* **Status**: Proposed | Accepted | Superseded by ADR-MMM
* **Date**: YYYY-MM-DD
* **Decision Makers**: <Names / Roles>

## Context

What problem, constraint, or force requires a decision now? Keep this factual and concise.

## Decision

What are we doing? State the choice clearly and unambiguously.

## Alternatives Considered

* **Alternative A**: Brief summary and why it was rejected.
* **Alternative B**: Brief summary and why it was rejected.

## Consequences

* **Positive**: What this enables or simplifies.
* **Negative / Trade-offs**: What becomes harder, slower, or more constrained.

## Revisit / Paydown Trigger (if deliberate debt)

Under what concrete condition should this decision be revisited or paid down?
(e.g., "When concurrent users exceed 50" or "Before adding a second storage backend.")
```

## 4. Tests & Verification

* Verify that every newly introduced major dependency, persistence schema paradigm, or cross-cutting boundary has either an accepted ADR or follows an existing bundle standard.

## 5. Known Limitations

* ADRs are ineffective if written for trivial local refactors; reserve them for decisions with lasting structural impact.
