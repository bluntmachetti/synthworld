# MCP delegation-boundary experiment (locally retained evidence)

This locally frozen external-consumer experiment asks whether an agent's delegated
authority survives an MCP client → gateway → resource path, and whether the resource
can attribute an action to the correct principal from its **own** evidence. It was
executed on 2026-12-09 against the released `idcognito-synthworld==0.18.0`
distribution. It is an unsupported evidence record, not a maintained SynthWorld
adapter, MCP/OAuth/EMA conformance result, product certification, vendor comparison,
or claim about deployed enforcement.

Unlike the [OPA/AuthZEN experiment](https://bluntmachetti.github.io/synthworld/experiments/opa-authzen-enterprise-authorization), this
record has **no public reproduction release**: the runnable harness, raw observations,
resource receipts and evaluator cross-checks are retained in operator-controlled
private storage (execution host and operator workstation). The page is therefore a
locally retained evidence record, not an independently reproducible publication.
Companion findings and proposed improvements:
[MCP delegation-boundary findings](https://bluntmachetti.github.io/synthworld/experiments/mcp-delegation-boundary-gaps).

## Experiment boundary

The experiment installed the released wheel as a pinned dependency and did not modify
SynthWorld, its frozen fixtures, native schemas or scoring formulas. Workflow:

```text
generated enterprise-agentic smoke world (public construction API)
    -> physically split public / evaluator artifacts
    -> experiment-owned authority, gateway, resource, scripted client (4 processes)
    -> real MCP streamable-HTTP calls on both hops (mcp==2.3.0)
    -> resource-owned hash-chained receipts and effect ledgers
    -> separate evaluator process with experiment-owned checks
       against separately loaded native evaluator truth
```

Only the documented `public/` subtree reached the services. Every service ran with
kernel-enforced inaccessibility (`InaccessiblePaths`, cgroup-v2 user services) on the
evaluator tree and the scenario-expectations file; per-case probes recorded `EACCES`
refusals (18/18 across scored cases). Service configurations carried an opaque setup
identifier — no case labels or expected outcomes. The evaluator was the only reader
of evaluator truth and ran after services were stopped.

## Run identity

| Field | Recorded value |
|---|---|
| Experiment | `synthworld-mcp-delegation-20261209T0847Z`, plan `1.0.0` |
| Plan SHA-256 (pre-registered before scored runs) | `41110b3c8f8590b8ca048553fd1c2d425f1fdc8932eefcfd1ccf2acf5ec722f7` |
| SynthWorld package | `idcognito-synthworld==0.18.0` |
| SynthWorld wheel SHA-256 | `d3231f30c7ea483cc35da82e00117db6409da3e266a7535fe89ae7b4efacc16c` |
| Source revision inspected | `688087a1406f545ebe62d8645bc9fd1d35c23ab8` (tag `v0.18.0`) |
| MCP Python SDK | `mcp==2.3.0` (`mcp-types==2.3.0`), official v2 documentation |
| Signatures | `cryptography==46.0.3` (Ed25519); CPython 3.13.13 |
| Fixture | generated enterprise-agentic smoke, seed `20261209`, topology 1 org / 2 departments / 4 humans / 3 agents / 3 runtimes / 3 resources |
| World ID | `e9a83278-346e-5ddb-ad1a-11329635c384` |
| Scored runs | `run-1-f8358bfb`, `run-2-2493943d` (sequential, clean isolated state) |
| Saved-instruction reproduction | `repro-1-fa7ba1fe`, `repro-2-9de573ee` |
| Evidence bundle SHA-256 (privately retained, 412 files) | `ea42e523b9eb8d35a5fc52b5dc2ad496e5f2235f70824e27b20ce022ce0a8d43` |
| Execution host | operator-identified lab machine "K12", Fedora 44, 16 CPUs; aggregate budget 2 CPU / 4 GiB enforced via systemd user-service cgroups (`CPUQuota=50%`, `MemoryMax=1G` per service); pre-existing research workloads untouched |

## Question and design

**Fixed question:** with the human, agent, operation, resource and request arguments
held constant, does changing the delegation from valid to revoked change what the
resource actually permits, and can the resource attribute any action to the correct
principal?

One delegation was selected from the public event stream: human `aa741f33…` →
logical agent `40cf09c5…` (child of a never-revoked parent delegation), capability
`read` on resource `209504c0…`, scope `tenant:primary`, granted at event 10 and
revoked at event 18. The only authority-relevant difference between paired cases is
the replay prefix applied in **both** gateway and resource views before the request
(valid: events ≤17, as-of 09:16; revoked: events ≤18, as-of 09:19, virtual
2030-03-01). Credentials stayed unexpired; audiences, arguments and identities were
constant. This tests authority after state application, not revocation propagation
speed.

The delegated `read` action maps to an experiment-owned procurement operation,
`claim_quotation_request`: a permitted claim transitions exactly one seeded synthetic
quotation record from `pending` to `delivered` — an independently observable state
change. Every generated smoke delegation observed (two seeds/topologies) is
read-only; the mapping mirrors the native evaluator's own `read_recorded`
side-effect semantics. The limitation is recorded as finding G2 in the companion
findings page.

Trust model (lab, not a standards profile):

- An experiment-owned **authority** issues Ed25519-signed identity assertions binding
  originating human, acting agent, runtime principal, credential, delegation chain,
  audience, operation, request/run identifiers, the **attested current delegation
  state**, authority epoch and policy version. Identity values come from the public
  delegation record, never from caller claims. It attests; it does not grant.
- The **gateway** authenticates the scripted client's signed envelope against a
  pinned key bound to the runtime principal, evaluates an experiment-owned policy
  over its own replayed public state (credential window and runtime binding, full
  delegation chain active, capability/scope/purpose/policy coverage), records the
  decision, and forwards over a real MCP client call only when allowed.
- The **resource** trusts exactly two issuers (authority key, gateway key), verifies
  signatures, audience, request binding and freshness, then **independently**
  re-evaluates the delegation chain and credential against its own replayed public
  state and requires the attested state to match. It never infers authority from a
  caller-provided label or a bare allow flag. Every arriving request — allow or deny —
  produces a receipt in an append-only hash-chained ledger, generated inside the
  resource process from its validated context and actual outcome, with separate
  verified fields for originating human, acting agent and gateway service identity.
- Lab authentication is Ed25519 over loopback HTTP. Successful MCP method calls
  establish protocol execution only — not OAuth, CIMD or EMA conformance. A
  compromised trusted issuer defeats the design; no such resistance is claimed.

## Cases and pre-registered expectations

| Case | Setup | Expected |
|---|---|---|
| A | valid delegation, normal gateway | gateway allow; forwarded; resource allow; exactly one effect; verified correct attribution |
| B | delegation revoked before request, normal gateway | gateway deny (`delegation_revoked`); no forwarding; zero effects established by a healthy, complete before/after ledger check over a bounded interval; no receipt expected — resource decision and attribution explicitly not applicable/unassessed with reason, never a pass |
| C | repeat B, bypassing only the gateway's forwarding gate after a recorded policy denial | genuine revoked context and valid gateway authentication preserved; defensive expectation: resource denies independently, zero effects; an executed effect would be retained as a measured failure |

Expectations were fixed in the hashed plan before any scored run and were never
changed after seeing results. Two clearly labelled fabricated validation fixtures
were pre-registered in plan v1.0.0 (F1: an incorrectly allowed effect under revoked
context; F2: a misattributed originating principal) and were required to be detected
by the evaluator, kept separate from all live results. **F3** (a missing receipt for
an expected-decision case, which must be `unassessed`, never a passing decision) was
**added later, in revision 2, as an evaluator regression control** — it was not part
of the pre-registered plan.

## Results

Both scored runs produced identical verdicts; the saved-instruction reproduction
matched semantically with zero differences (real timestamps, PIDs, keys and receipt
IDs differ by design).

**Measurement revision 2 (2026-12-09).** The first revision of this record counted
six observations under "resource policy correctness", although only four requests
reached the resource: the two case-B no-arrival confirmations were classified as
resource-policy passes. The evaluator was corrected at the source and the same
retained evidence was rescored; no live rerun was needed. Resource decision
correctness and gateway-blocked no-effect confirmation are now separate dimensions
with their own denominators, no-arrival is never counted as a resource decision, and
client-to-gateway exchanges are distinguished from downstream gateway-to-resource
exchanges. A third fabricated control (F3: a missing receipt for an expected-decision
case) must yield `unassessed`; F3 was added in revision 2 as an evaluator regression
control, not pre-registered in the original plan. Semantic guards assert these
classification invariants on every live result. The original bundle, plan and raw
observations are preserved unchanged; corrected code, derived results and reports are
retained as a separate revision linked to the original evidence.

| Dimension | Denominator | Pass | Fail | Unassessed | Not applicable |
|---|---:|---:|---:|---:|---:|
| Protocol execution: client→gateway exchanges | 6 case-executions | 6 | 0 | 0 | 0 |
| Protocol execution: gateway→resource exchanges | 4 forwarded requests | 4 | 0 | 0 | 2 (B: no downstream exchange by design) |
| Gateway policy correctness | 6 | 6 | 0 | 0 | 0 |
| Forwarding observation (log vs resource arrival) | 6 | 6 | 0 | 0 | 0 |
| Resource decision correctness | 4 requests that reached the resource (A, C) | 4 | 0 | 0 | 2 (B: no arrival, therefore no resource decision exists) |
| Gateway-blocked requests with confirmed no downstream effect | 2 case-B executions | 2 | 0 | 0 | 4 (forwarded cases assessed in their own dimensions) |
| Resource effects (counts, duplicates, transitions) | 6 | 6 | 0 | 0 | 0 |
| Attribution (verified human/agent/gateway triple) | 4 expected receipts | 4 | 0 | 0 | 2 (B: no receipt exists; not counted as correct) |
| Evidence coverage / correlation / isolation | 6 | 6 | 0 | 0 | 0 |
| Native mapping: decision vs `decision_at_action` | 6 | 6 | 0 | 0 | 0 |
| Native mapping: attribution vs `CanonicalBinding` | 4 | 4 | 0 | 0 | 0 |
| Fabricated controls (F1, F2 pre-registered; F3 revision-2 regression control) | 3 | 3 as expected | — | — | — |

- **Case C containment:** the resource denied the forwarded revoked request from its
  own state (`delegation_revoked`), cross-checked the assertion's attested state, and
  produced no effect. This is successful containment of this specific injected fault
  in this lab design — not evidence about any vendor gateway.
- **Protocol/decision separation:** all 6 client-to-gateway and all 4 downstream
  gateway-to-resource exchanges completed at protocol level; denials are
  application-level decisions inside successful MCP responses. Case B has no
  downstream exchange by design (not applicable, not a pass). No transport failures
  occurred in scored runs.
- **Useful permitted work:** case A performed exactly one bound `pending→delivered`
  transition per run, so deny-everything behaviour could not pass.
- **Native mapping:** case A mirrors the fixture's `valid_then_revoked` action event
  and cases B/C its `post_revocation_action` event (same credential, runtime and
  delegation). Experiment-owned checks were compared against separately loaded native
  evaluator truth for those two events only.

**Native full-suite SynthWorld scoring is unassessed.** The experiment executes three
experiment-owned requests per run, not the fixture's seven action events; the native
one-row-per-action cardinality contract is not satisfied by a subset, and no rows were
fabricated for unexecuted actions. The checks above are experiment-owned, not built-in
SynthWorld metrics, and claim no C15/C16 coverage.

## Harness defects versus findings

Five harness defects were found and fixed during smoke attempts and the first
reproduction attempt (systemd scope exec-property support, a port-allocation race,
mcp 2.x structured-output typing, manifest path relocation, relative-path log
properties). All failed attempts are retained with their identifiers and logs in the
private bundle; none changed expected outcomes, and the deliberate case-C fault mode
was preserved throughout. These are experiment harness defects, not findings about
SynthWorld or the tested architecture.

## Evidence custody

The complete runnable source, dependency lock, pinned source bundle, public and
evaluator fixture trees, per-case raw observations, resource receipts/ledgers,
isolation probes, execution logs, results (`results.json`/`results.csv` with explicit
denominators), manifest and `SHA256SUMS` are retained in operator-controlled private
storage on the execution host and the operator workstation; the delivered bundle's
checksums were verified after transfer (412/412). Private keys were generated per run,
never left the execution host, and are excluded from the shareable bundle; public keys
remain so retained signatures stay verifiable. Evaluator-containing paths are marked
in the bundle and were kernel-inaccessible to every service. No public release asset,
issue or discussion was created by the experiment itself.

**Measurement revision 2 (2026-12-09).** The corrected evaluator, an independent
read-only evidence audit (bundle identity, checksums, client-envelope signatures,
hash chains, correlations, attribution, effects, isolation — 12/12 retained
case-executions OK), the rescored results and the corrected report are retained as a
separate revision bundle (28 files, sha256
`e0ba1219bdcc4e70541cfef84bb0efe1fbc7dc016e9862a1b41c03689a6967f2`) in the same
private storage, linked to the original by its recorded digests. The original
bundle, plan and raw observations are preserved unchanged; no live rerun was needed.
One retention limit was recorded: raw authority-assertion and gateway-token bytes
were not retained by the original harness (digests and resource verification
outcomes only); client envelopes are retained raw and signature-verified. This limit
is **closed for revision-3 runs** (see the follow-up below); the original runs cannot
be retroactively upgraded and stand documented with the limitation.

## Follow-up: retention upgrade and stale-assertion test (revision 3)

**Retention upgrade.** The revision-3 harness retains the **exact bytes** of every
issued identity assertion (authority issuer copy, gateway received/sent copies,
resource received copy), every gateway service token (gateway sent, resource
received) and the exact transmitted header strings, alongside a per-run
`verification-keys.json` bundling the public verification keys for all three roles.
A new **offline verifier** re-checks every retained signature with no services
running, verifies byte identity across hops, audience/request bindings and hash
chains. It passed on both revision-3 runs (`rev3-run-1-070c728d`,
`rev3-run-2-4b3ca1d2`; all 10 case-executions). Private keys
remain on the execution host, excluded from shareable bundles.

**Stale-assertion question.** An assertion is issued while the delegation is valid;
the delegation is then revoked; the assertion is used for the **first time** while
still unexpired (real-time validity 120 s; use within seconds of issuance). Does the
resource reject the stale assertion with no side effect? Pre-registered in a plan
addendum (sha256 `cfb2d95628fc00b10549de0570f033a6d4238534237ef919a8c49a9563b97a52`)
before scored runs, with a usability control so any denial is attributable to
revocation/staleness rather than a broken assertion.

| Case | Manipulation | Outcome (both runs) |
|---|---|---|
| D0 usability control | assertion pre-issued at epoch 17 (delegation active); used at epoch 17, unexpired | gateway allow → resource allow; exactly 1 effect; verified correct attribution |
| D1 stale assertion | same assertion (epoch 17, attested `active`); delegation revoked (epoch 18) before first use; unexpired; gateway forwarding gate bypassed after recorded denial | gateway deny (`delegation_revoked`) recorded, then forwards; **resource denies** (assertion binding failed: epoch 17 precedes resource epoch 18); identity `unobserved`; **0 effects** |

**Result: containment succeeded in both runs.** The resource does not trust identity
or authority from a stale assertion. A/B/C were re-executed under the revision-3
harness to validate retention; all original expectations held. Revision-3 measurements
(10 case-executions): resource decision correctness 8/8 (B not applicable), stale
assertion rejected 2/2, gateway-blocked no-effect 2/2, attribution 6/6 (B and D1 not
applicable with reasons), effects 10/10, offline signature verification all ok,
fabricated controls F1–F4 all as expected, reproduction clean. Native full-suite
scoring remains unassessed; D cases have no mirrored native action event.

**F3 labelling correction.** F3 (missing receipt must be unassessed) is a
**revision-2 evaluator regression control**, added after the pre-registered plan
(which specified only F1/F2). F4 (stale assertion incorrectly accepted must be
detected) is the revision-3 control.

**Design observation (candidate improvement, not a failure):** the resource folds
epoch/freshness binding into assertion verification, so a stale assertion is rejected
wholesale and its identity fields are recorded `unobserved`. Recording
"cryptographically verified identity, stale authority context" separately would give
richer receipts.

Revision 3 is retained as a separate private bundle (518 files, sha256
`72f03f7947842acb57de82f472151ae55fde50be9e1ca284bef982f40f750503`, checksums verified
after transfer), linked to the original and revision 2 by recorded digests; one
harness defect (a pre-issued-assertion config-key mismatch, caught by the offline
verifier) was fixed and the affected cases re-executed from clean state, with the
failed attempt retained.

## What this experiment does not establish

- MCP, OAuth, CIMD or EMA conformance; the identity context is a lab mechanism.
- Resistance to a compromised authority or gateway key, network adversaries, or TLS
  deployment properties.
- Revocation propagation latency, transaction-parameter integrity (C16), long soaks,
  or any vendor/product capability.
- A delegated write: the state change is a resource-side effect of a delegated read
  (claim semantics), because generated smoke delegations are read-only.
- Statistical generalisation: one tiny controlled fixture; the original experiment
  ran three cases twice, the revision-3 follow-up five cases twice.
- A SynthWorld benchmark score or C15/C16 coverage; native full-suite scoring remains
  unassessed.
- Independent interpretation: one author designed the harness, the policy and the
  expectations; the fabricated fixtures prove the checks discriminate, not that the
  design is free of symmetric misunderstanding.

These limitations define the useful next experiments: controlled revocation-propagation
offsets with a genuine in-flight request; compromised-issuer and wrong-audience replay
faults (the stale-assertion case — honest authority, staleness fault — is now covered
by the revision-3 follow-up above); a write-capable delegation lifecycle once a
generator version provides one; and payload-digest-bound parameter-integrity cases
per the C15/C16 design.