# MCP delegation-boundary findings and proposed improvements

Companion to the [MCP delegation-boundary evidence record](https://bluntmachetti.github.io/synthworld/experiments/mcp-delegation-boundary)
(2026-12-09, SynthWorld 0.18.0). These are **proposals for review**, not implemented
changes, and not newly discovered where a known design or catalogue entry already
covers them. No SynthWorld core change was required to run the experiment: the public
construction APIs, the public-only loader and the physically split artifacts were
sufficient. Evidence references below point at the privately retained evidence bundle
(see the record page for custody and digests) or at repository locations at the pinned
revision.

Categories are kept separate: capability/contract gaps, documentation/usability gaps,
experiment harness defects, tested-architecture behaviour, and protocol limits outside
SynthWorld's responsibility.

## G1 — Resource-owned receipt contract with verified attribution (HIGH)

**Category:** capability/contract gap. The reporting-versus-enforcement boundary is
known and stated in `agent-authority-contract/README.md`; the receipt representation
itself is not covered by any existing or designed contract (the C15/C16 design targets
credential-to-grant binding and parameter integrity, not resource-owned receipts).

**Problem.** The opt-in reference target records effects as digests of
(action, request ID, target) — see
`agent-authority-contract/reference-deployment/service.py` (`/effect` endpoint and
observation rows) — and no observation/receipt contract carries a *resource-verified*
originating principal, acting agent and authenticated gateway service identity as
three separate values with verification outcomes and an explicit no-effect outcome for
denied arrivals. The trace contract scores **reported** attribution against truth.

**Evidence.** The experiment's case-C containment finding (resource independently
denied a forwarded revoked request; zero effects; verified human/agent/gateway triple)
is expressible only in experiment-owned receipt fields; no native schema can receive
it. Retained receipts: bundle `runs/*/cases/*/resource-state/receipts.jsonl`;
experiment-owned attribution passed 4/4 and resource-decision correctness 4/4
(reached-resource denominator), with gateway-blocked no-effect confirmations 2/2
reported separately (measurement revision 2; see the record page).

**Impact.** Without a receipt contract, live-harness results cannot distinguish
"the gateway said deny" from "the resource actually withheld the effect and can prove
who it thought acted".

**Smallest useful change.** A new independently versioned receipt/observation contract
family in `agent-authority-contract/schemas/`, generated from a pydantic model beside
the existing observation contracts: request/run IDs, operation, resource ID, argument
digest, three identity fields each with an identity basis
(verified-assertion / asserted-label / unobserved), delegation reference and chain,
issuer verification outcomes, authority epoch/policy version, decision, effect ID or
explicit no-effect, timestamps, hash-chain binding. Optionally emit it from the
reference target. Do not extend frozen `1.0.0` schemas in place.

**Acceptance criteria.**
1. Schema and model validate a receipt with three distinct verified identity fields
   and verification outcomes; reject receipts conflating gateway identity with the
   originating principal.
2. Discriminating tests detect a misattributed receipt and an incorrectly allowed
   effect under revoked context (the experiment's F1/F2 fabricated fixtures are a
   ready-made corpus, retained in the bundle).
3. Explicit no-effect plus healthy before/after evidence is representable for
   gateway-blocked requests; missing evidence is unassessed, never a pass.
4. Frozen artifacts and checksums remain byte-identical; new family independently
   versioned; `GOLDEN_REVIEW.md` record if any frozen benchmark is touched.

**Where:** contract directory plus optional reference-deployment emitter; not core
`synthworld` models.

## G2 — Generated delegations are read-only (MEDIUM)

**Category:** capability gap (generator), newly observed.

**Problem.** Every `delegation_granted` capability in generated smoke worlds carries
`actions=("read",)` only — verified at seed 20261209 (minimal topology) and seed
20260814 (default smoke). Experiments needing a delegated state-changing operation
must invent a read-with-effect mapping (this experiment) or hand-construct a world
outside the supported generator.

**Evidence.** Bundle `evidence/fixture-selection.json`; the record page's operation
mapping. Native truth's own `expected_side_effect: "read_recorded"` shows the fixture
already models read-with-effect semantics.

**Smallest useful change.** A new versioned generation-config knob (for example a
capability action mix) or an additional case family in a **new** event-schedule
version including at least one write-capable delegation with a grant→revoke lifecycle.
The released smoke schedule stays byte-identical.

**Acceptance criteria.** Generated world contains a write-capable delegation with both
grant and revocation events; deterministic for fixed seed/config; integrity metrics
pass; new schedule/config version literals; regenerated checksums with a review
record; documentation updated.

**Where:** `src/synthworld/agentic/enterprise/generated.py` (new version family).

## G3 — No supported subset/selected-case evaluation path (MEDIUM)

**Category:** evaluation ergonomics; the cardinality rule itself is known and
documented (`agent-authority-contract/adapter-template/README.md`).

**Problem.** The native scorer requires exactly one trace row per fixture action
event. A controlled experiment executing a subset (here: three experiment-owned
requests mirroring two of seven fixture actions) cannot obtain any native score
without fabricating rows. The honest outcome used here — native full-suite unassessed
plus experiment-owned checks against separately loaded native truth — works but is
undocumented as a pattern.

**Evidence.** Bundle `results/results.json` (`native_full_suite_scoring:
"unassessed"` with reason); the record page's native-mapping section.

**Smallest useful change.** A documented selected-case report pattern, optionally
with a helper that loads native truth for a declared `action_event_id` subset and
emits experiment-owned checks with explicit denominators and no built-in metric
names. A subset submission contract validating cardinality against the declared
subset is the larger alternative.

**Acceptance criteria.** The declared subset validates against the public scenario;
undeclared extras are refused; experiment-owned checks never emit built-in metric
names; the denominator rule is documented; full-suite behaviour unchanged.

**Where:** `docs/guides/agent-authority.md` plus an optional
`synthworld.agentic.enterprise` helper. Optional convenience, not an observed blocker.

## G4 — No maintained public-event → authority-state adapter template (MEDIUM)

**Category:** usability/examples gap, newly observed.

**Problem.** Every live integration re-implements the same translation: replay public
events in `event_index` order into an authority view, then map fixture identities to
lab credentials or assertions. This experiment wrote its own replay and issuer; the
[OPA/AuthZEN experiment](https://bluntmachetti.github.io/synthworld/experiments/opa-authzen-enterprise-authorization) likewise built its
own mapper; the reference deployment hides its equivalent inside a Docker harness.
The adapter template covers trace emission, not authority-state replay.

**Evidence.** The record page's design section; the OPA page's "experiment-owned
deterministic mapping".

**Smallest useful change.** A second consumer-neutral adapter template:
authority-state replay — public-only loader, ordered state application, and a typed
state-snapshot projection (delegation/credential/runtime tables, revocation set,
epoch), demonstrating the valid-then-revoked prefix pattern. No credentials, no
product types.

**Acceptance criteria.** Runs against a generated smoke public tree; deterministic;
never imports evaluator modules; tests cover prefix-boundary semantics (state at
event N versus N+1); linked from the agent-authority guide.

**Where:** `agent-authority-contract/adapter-template/` or `examples/`.

## G5 — Denial-reason reporting (SW-AA-C13): new live evidence for a known gap (MEDIUM)

**Category:** capability/contract gap — **known** (`control-catalogue.yaml` lists
SW-AA-C13 `absent`); this experiment adds live evidence, not a new discovery.

**Problem.** The observed-action trace schema has no failure-reason field. Both
enforcement points produced ordered reasons (`delegation_revoked`), and the resource's
denial reason was independently derived — exactly the information C13's invariant
needs, lost at the native submission boundary.

**Evidence.** Bundle gateway decision logs and resource receipts; evaluator-side
`AuthorityTruth.failure_reasons_at_action` already exists.

**Smallest useful change.** An optional `failure_reasons` observation field in the
next trace contract version (a schema change, per the catalogue), with precedence
rules from `agent-authority-contract/docs/failure-reason-precedence.md`.

**Acceptance criteria.** A denial-for-wrong-reason case becomes scoreable; frozen
versions unchanged; the catalogue vocabulary test updated in both directions.

**Where:** core trace contract version transition.

## G6 — C15/C16 remain design-only (KNOWN, tracked)

**Category:** capability/contract gap already covered by an accepted design
(`agent-authority-contract/docs/c15-c16-contract-design.md`); no new discovery
claimed.

**Problem.** `Credential` in `src/synthworld/agentic/models.py` carries
issuer/subject/allowed-runtimes/window only — no delegation, audience, resource,
action or scope binding. The experiment's authority assertion supplied that binding
experiment-owned.

**Recommendation.** Proceed with the C15/C16 families as designed; the experiment's
assertion and receipt shapes (G1) are candidate inputs for the use-time replay and
observation surfaces. The design's gate on EADS agent/NHI conversion stands.

## G7 — Documentation notes (LOW)

1. The read-only capability limitation of generated smoke delegations is undocumented
   in `docs/guides/agent-authority.md` and the scale-tier guide; one sentence prevents
   wasted design cycles (G2 evidence).
2. `agent-authority-contract/reference-deployment/README.md` could state plainly that
   the protected target's effect receipt carries no originating-principal attribution
   (currently visible only in `service.py`).
3. Link the G3 selected-case pattern from `adapter-template/README.md`.

## Not SynthWorld gaps

- **Experiment harness defects:** systemd scope exec-property support, a
  port-allocation race, mcp 2.x structured-output typing, manifest path relocation,
  relative-path log properties. All fixed and retained in the bundle; expected
  outcomes unchanged.
- **Tested-architecture behaviour:** the experiment-owned gateway/resource design
  contained the injected forwarding-gate fault. A positive result about that lab
  design within its stated trust limits — not evidence about any vendor gateway, and
  not a substitute for G1 (the receipt shape that made the finding expressible is
  experiment-owned).
- **Protocol/host limits:** mcp 2.3.0 requires serializable return annotations for
  structured output; `systemd-run --scope` rejects exec properties; MCP header
  carriage of lab identity context is an experiment mechanism, not a standards
  profile.

## Priority summary

| ID | Priority | Category | New? | Where |
|---|---|---|---|---|
| G1 | HIGH | contract (receipt/attribution) | shape new; boundary known | contract + optional reference emitter |
| G2 | MEDIUM | generator capability | newly observed | new generator/schedule version |
| G3 | MEDIUM | evaluation ergonomics | rule known; mode missing | docs + optional helper |
| G4 | MEDIUM | examples/adapter | newly observed | adapter-template/examples |
| G5 | MEDIUM | contract (C13) | known absent; new live evidence | trace version transition |
| G6 | tracked | contract (C15/C16) | known design | per accepted design |
| G7 | LOW | docs | newly observed | guides/READMEs |

None of these should be implemented by editing frozen `1.0.0` contracts in place.