# Engineering Foundations — Development Guidance

This bundle establishes technology-independent engineering principles for human developers and AI engineering agents. Its goal is maintainable, understandable, and dependable software — not bureaucratic compliance.

## Normativity Legend

* **`[Mandatory]`**: Non-negotiable constraint. Violating it requires explicit human sign-off and a documented reason.
* **`[Recommended]`**: Default engineering practice. Deviate when the context justifies it, and note why if the deviation is non-obvious.
* **`[Investigate]`**: Warning sign that triggers inspection and judgment, never automatic mechanical refactoring.
* **`[Context-dependent]`**: Trade-off space where the right choice depends on problem scale, risk profile, or delivery stage.

---

## 1. Human Authority Over Architectural Decisions

* **`[Mandatory]`** Humans retain final authority over system architecture, public contracts, security boundaries, data ownership, and irreversible trade-offs.
* **`[Mandatory]`** AI agents must not silently alter architectural boundaries, replace core dependencies, relax security checks, or invent unspecified product behavior to make a task easier to complete.
* **`[Mandatory]`** When specifications, existing code, and guidance conflict, stop and surface the conflict clearly rather than guessing silently.
* **Why it matters**: Architectural mistakes compound faster than local code defects and are far more expensive to unwind. Speed of generation never justifies unreviewed structural drift.
* **When exceptions apply**: Exploratory prototypes explicitly marked as throwaway experiments may test alternative architectures, provided findings are reviewed before promotion into production code.

---

## 2. Modular Architecture & Separation of Responsibilities

* **`[Recommended]`** Organize code around cohesive domain responsibilities and clear data flow rather than arbitrary technical layers.
* **`[Recommended]`** Separate pure domain logic (state transitions, validation, formatting, business rules) from I/O, persistence, network transport, and UI rendering.
* **`[Recommended]`** Keep module interfaces narrow: expose operations and invariants, not internal representation details that force callers to couple to implementation choices.
* **`[Investigate]`** Circular dependencies between modules, "god" objects that accumulate unrelated state, or changes to one feature routinely requiring edits across many unrelated modules.
* **Why it matters**: Pure core logic can be understood, refactored, and tested without spinning up databases, networks, or UI event loops. Narrow interfaces limit blast radius when requirements evolve.
* **When exceptions apply**: Very small utilities, CLI scripts, or early vertical slices may keep domain and I/O in a single module until natural boundaries emerge.

---

## 3. Readability & Maintainability

* **`[Recommended]`** Optimize code for the reader who will debug it six months later under time pressure, not for the writer trying to minimize keystrokes.
* **`[Recommended]`** Prefer explicit control flow, descriptive names grounded in domain terminology, and early returns over deeply nested conditionals or clever one-liners.
* **`[Recommended]`** Keep functions focused on a single coherent step. Extract helpers when a block has a clear name and responsibility, not merely to satisfy a line-count metric.
* **`[Investigate]`** Functions with deep nesting (4+ levels), long boolean flag parameter lists, or implicit state mutations that require reading the entire file to understand a single call.
* **Why it matters**: Most engineering time is spent reading, diagnosing, and modifying existing code. Clarity reduces defect rates far more reliably than stylistic uniformity alone.

---

## 4. Appropriate Source File & Module Size

* **`[Investigate]`** A source file exceeding approximately **500 lines** should trigger investigation into whether it combines distinct responsibilities that belong in separate modules.
* **`[Mandatory]`** Do **not** split files mechanically solely to stay under a line count. Artificial splitting that scatters tightly coupled logic across many tiny files harms readability and navigation.
* **Why it matters**: Large files often accumulate unrelated concerns, hidden shared state, and tangled dependencies. Conversely, arbitrary fragmentation creates indirection without improving modularity.
* **When exceptions are appropriate**: Cohesive tables, parser grammars, generated protocol bindings, exhaustive state-machine matchers, or comprehensive test suites often read better as a single longer file than as artificially fragmented parts.

---

## 5. Investigate Existing Libraries Before Building Custom Solutions

* **`[Recommended]`** Before implementing non-trivial infrastructure (parsing, cryptography, date/time handling, HTTP clients, serialization, virtualized lists, rich text editing, diffing), investigate established standard-library features and well-maintained ecosystem packages.
* **`[Mandatory]`** Never roll custom cryptography, authentication protocols, or ad-hoc parsers for security-sensitive formats (TLS, JWT verification, SQL escaping, HTML sanitization).
* **`[Context-dependent]`** Building a small, focused local implementation is often preferable to adding a heavy dependency when the requirement is trivial (e.g., a 20-line helper), when existing libraries impose incompatible architectural constraints, or when dependency surface area is a primary risk.
* **Why it matters**: Mature libraries encode years of edge-case fixes (Unicode, time zones, protocol quirks, platform differences). Yet indiscriminate dependency adoption creates supply-chain, build-time, and upgrade burdens.

---

## 6. Dependency Selection & Evaluation

* **`[Recommended]`** Evaluate every new third-party dependency against five criteria before adding it (see [artifacts/dependency-evaluation-checklist.md](artifacts/dependency-evaluation-checklist.md)):
  1. **Fit & scope**: Does it solve the actual problem cleanly without forcing an unwanted framework?
  2. **Maintenance & community health**: Active maintenance, responsive issue handling, clear release history, and bus factor.
  3. **License compatibility**: Compatible with the project's distribution and legal requirements.
  4. **Transitive footprint & security**: Reasonable dependency tree, no unmaintained or vulnerable transitive crates/packages, minimal native build fragility.
  5. **Exit cost**: How hard is it to replace if abandoned? Isolate high-churn external dependencies behind a thin internal boundary.
* **`[Mandatory]`** Never add a dependency solely because an agent remembers its name; verify that it exists, is maintained, and supports the required version and platform.
* **`[Investigate]`** Adding a second dependency that solves the same problem as one already in the project (e.g., two HTTP clients, two logging frameworks, two date libraries).

---

## 7. Avoidance of Premature Abstraction & Unnecessary Infrastructure

* **`[Recommended]`** Prefer concrete, direct implementations for the first one or two uses. Extract shared abstractions once a real pattern recurs across distinct call sites and the axis of variation is known.
* **`[Recommended]`** Avoid speculative extension points: unused plugin systems, generic repository layers over a single database, event buses for synchronous in-process calls, or configuration flags for hypothetical future requirements.
* **`[Investigate]`** Interfaces/traits with only one implementation (unless required for a real test seam at an external I/O boundary) or pass-through wrapper layers that add indirection without enforcing invariants.
* **Why it matters**: Wrong abstractions are much harder to undo than modest duplication. Code that does not exist has zero bugs and zero maintenance cost.
* **When exceptions apply**: Public library APIs, multi-platform hardware/OS boundaries, and external service adapters often justify an explicit interface upfront because changing them later breaks callers or blocks testing.

---

## 8. Error Handling & Observability

* **`[Mandatory]`** Never silently swallow errors. Every failure path must either recover intentionally, propagate with context, or report clearly to the user/operator.
* **`[Mandatory]`** Never include secrets, credentials, access tokens, or unnecessary personally identifiable information (PII) in logs, error reports, or telemetry payloads.
* **`[Recommended]`** Preserve causal chains and add domain context (what operation failed and on which identifier) as errors cross module boundaries.
* **`[Recommended]`** Distinguish between **expected operational failures** (invalid input, network timeout, permission denied, missing file — handle gracefully with actionable messages) and **invariant violations / programmer bugs** (assert or fail fast rather than corrupting state).
* **`[Recommended]`** Use structured logging with consistent severity levels (`error`, `warn`, `info`, `debug`, `trace`) so failures can be correlated without reproducing the environment from scratch.
* **Why it matters**: Unexplained failures and silent fallbacks turn minor operational glitches into hours of blind debugging and subtle data corruption.

---

## 9. Testing Strategies

* **`[Recommended]`** Match the test type to the risk rather than chasing an arbitrary line-coverage percentage:
  * **Unit tests**: Pure domain logic, edge cases, parsers, state transitions, and invariants. Fast, deterministic, zero external I/O.
  * **Integration tests**: Real boundaries — database queries, filesystem operations, serialization round-trips, subprocesses, and API contracts.
  * **Regression tests**: Add a targeted test reproducing every non-trivial bug before or alongside the fix.
  * **End-to-end / smoke tests**: Small set of high-value user workflows verifying wiring across subsystems.
* **`[Mandatory]`** Tests must be deterministic and isolated: no dependence on wall-clock timing races, shared mutable global state, or external internet availability unless explicitly tagged as an external/manual suite.
* **`[Investigate]`** Tests that mirror implementation details via excessive mocking (breaking on safe refactors while missing real integration bugs) or flaky tests that are retried instead of fixed.
* **Why it matters**: Tests exist to give confidence during change. Brittle mock-heavy tests slow refactoring without preventing production failures.

---

## 10. Security Fundamentals

* **`[Mandatory]`** Validate and bound all untrusted inputs at system boundaries (user input, files, network responses, environment variables, subprocess output).
* **`[Mandatory]`** Never commit secrets, API keys, private keys, or credentials to version control. Load them from secure stores or environment configuration outside the repository.
* **`[Mandatory]`** Prevent injection across all interpreters: use parameterized queries for SQL, pass argument arrays (never shell-interpolated strings) when spawning subprocesses, and escape/sanitize output for the target rendering context.
* **`[Recommended]`** Apply least privilege to file permissions, tokens, network exposure, and process capabilities.
* **`[Recommended]`** Guard against resource exhaustion from untrusted inputs (unbounded memory allocation, zip bombs, path traversal `../`, infinite recursion, missing timeouts).
* **Why it matters**: Security flaws are rarely fixed by after-the-fact hardening; safe defaults at boundaries prevent entire bug classes.

---

## 11. Documentation

* **`[Recommended]`** Document **why** a non-obvious decision, invariant, workaround, or constraint exists — not **what** self-explanatory code already says.
* **`[Recommended]`** Maintain accurate top-level entry points (`README.md`) covering purpose, local setup, verification commands, and architectural overview.
* **`[Recommended]`** Record significant architectural choices and deliberate trade-offs in short, versioned Architecture Decision Records (ADRs; see [artifacts/architecture-decision-record.md](artifacts/architecture-decision-record.md)).
* **`[Investigate]`** Stale comments or docs that contradict the implementation. Outdated documentation is worse than missing documentation because it misleads readers and agents alike.
* **Why it matters**: Code explains *how*; documentation preserves *intent*, *constraints*, and *context* that cannot be inferred from syntax alone.

---

## 12. Performance & Responsiveness

* **`[Recommended]`** Measure before optimizing. Profile realistic workloads and data sizes before adding caching, concurrency, or algorithmic complexity.
* **`[Recommended]`** Design for responsiveness at the architectural level: keep blocking I/O and heavy computation off interactive UI threads and request-critical paths, bound memory and queue sizes, and avoid obvious $O(n^2)$ work on unbounded inputs.
* **`[Context-dependent]`** Micro-optimizations that reduce readability are justified only in measured hot paths with clear latency, throughput, or memory budgets, and should include a brief comment explaining the measurement that motivated them.
* **Why it matters**: Premature micro-optimization complicates code for negligible gain, whereas neglecting architectural responsiveness (blocking UI threads, unbounded loads) produces sluggish software that is painful to retrofit.

---

## 13. Pragmatic Delivery & Deliberate Technical Debt

* **`[Recommended]`** Deliver working, verifiable vertical slices rather than speculative horizontal layers.
* **`[Context-dependent]`** Taking on deliberate technical debt is acceptable when shipping a time-sensitive milestone, validating a product hypothesis, or working around an upstream limitation — **provided** the debt is:
  1. **Explicitly acknowledged** by a human decision-maker.
  2. **Scoped and isolated** so it does not leak across module boundaries.
  3. **Documented** with the trigger condition for paying it down (e.g., "before multi-user support" or "when dataset exceeds 10k items").
* **`[Mandatory]`** Never disguise accidental sloppiness (unhandled errors, missing input validation, broken tests, leaked secrets) as "pragmatic technical debt."
* **Why it matters**: Deliberate debt is a strategic tool; undocumented, uncontained shortcuts silently erode velocity until every change becomes risky.

---

## 14. Integrity of Authoritative Inputs & Context

* **`[Mandatory]`** Never silently truncate, drop, or partially omit authoritative specifications, mandatory guidelines, security policies, or recorded human decisions when passing them between subsystems or to AI agents.
* **`[Mandatory]`** If mandatory inputs exceed a transport, storage, or model limit, fail explicitly and surface the constraint for a human decision rather than silently discarding trailing content.
* **`[Mandatory]`** A subsystem or AI agent must not claim complete evaluation, validation or verification when it has processed only a subset of the required inputs or evidence. Explicitly communicate the resulting limitations.
* **`[Recommended]`** Clearly separate **display/preview bounds** (e.g., UI card summaries, log previews — always visibly marked as truncated) from **authoritative execution inputs** (which must remain complete or reference an accessible canonical source).
* **`[Recommended]`** When an AI agent has direct filesystem or tool access, point it to the canonical repository documents in addition to (or instead of) fragile inlined excerpts, and verify those files are accessible in the agent's execution environment.
* **`[Context-dependent]`** Optional or exploratory context (conversation history, reference examples, large diffs) may be deliberately selected, windowed, or summarised when the omission is explicit and does not hide mandatory constraints.
* **Why it matters**: Silent truncation introduces silent correctness and compliance failures — later sections of multi-bundle guidelines or specifications quietly disappear while both human and agent assume full rules were applied.
