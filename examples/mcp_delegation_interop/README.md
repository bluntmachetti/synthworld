# MCP delegation negative-case pack (v0.1)

This repository-only example generates a deterministic pack of negative test cases for
one question: **what happens when a workload or client authenticates correctly, but the
user's delegation is absent, revoked, expired, or issued for something else?**

The pack is optional pre-flight material for implementers taking part in the OpenID
Foundation AI Identity Management Community Group's second MCP Security Interop
(testing until 1 March 2027). That event's pass criteria record successful flows
only; this pack covers the rejections. Tracking issue:
[#166](https://github.com/bluntmachetti/synthworld/issues/166).

What it is not:

- It is not interop evidence. Results from this pack neither earn nor imply interop
  checkmarks, and they are not peer test runs.
- It is not a SynthWorld benchmark family, a conformance suite, or a certification.
  No registry entry exists for it.
- The answer keys ship with the pack. Keeping public cases and expected outcomes in
  separate files is API hygiene, so a system under test is never handed its answers by
  accident. It is not secrecy.

## Quick start

From the repository root:

```bash
uv run python -m examples.mcp_delegation_interop generate --output mcp-pack
uv run python -m examples.mcp_delegation_interop baseline reference \
  --public mcp-pack/public --profile london-2027-03+id-jag-06 --output reference.json
uv run python -m examples.mcp_delegation_interop validate \
  --public mcp-pack/public --submission reference.json
uv run python -m examples.mcp_delegation_interop score \
  --public mcp-pack/public --evaluator mcp-pack/evaluator \
  --submission reference.json --output reference-report.json
```

`generate`, `baseline`, and `validate` never read the evaluator tree. `generate`
refuses to overwrite an existing directory and prints the commitment digest.

## What the pack contains

| Path | Contents |
|---|---|
| `public/cast.json` | Fictional issuers, users, client workloads (CIMD URL, SPIFFE ID, trust domain, bundle endpoint), MCP servers and their tools, a gateway, and the identity provider's delegation grants |
| `public/cases.jsonl` | One row per case instance: role under test, setup, credential templates, stimulus, and timing step |
| `public/manifest.json` | Source-world identity, error-code profiles and their pinned revisions, declarable policies, timing parameters, and file digests |
| `evaluator/expected.jsonl` | Expected decision, status, error codes, checks, and effect count, each with a normative strength, citations, and rationale |
| `evaluator/manifest.json` | Binds the expected outcomes to the exact public manifest |
| `SHA256SUMS` | Digests of every file, checkable with `sha256sum -c` |

The cast comes from a generated enterprise-agentic smoke world's **public** tree
(seed 20261209, the fixture of the
[MCP delegation-boundary experiment](https://bluntmachetti.github.io/synthworld/experiments/mcp-delegation-boundary)).
Humans become users, logical agents with their runtimes become client workloads,
resources become MCP servers, and delegation grants become identity-provider policy
grants. Pass `--world-public <dir>` to `generate` to derive a pack from another
generated public tree instead. The generator never reads SynthWorld evaluator truth.

Every host name is under the reserved `.example` domain, and every identifier is an
opaque UUID5 value. **The pack ships no keys, SVIDs, ID-JAGs, or tokens.** Credential
templates describe what to mint (issuer, subject, audience, `client_id`, `typ`, expiry,
signing bundle). You mint real credentials in your own test infrastructure and map the
pack's opaque handles to them.

## Cases

The pack has 32 single-step cases and 4 three-step revocation-timing cases. Each case
has two instances drawn from different cast members, so there are 88 instances in
total. Each negative case changes exactly one element of an otherwise valid request.

The target families are `delegation_absent` and `delegation_revoked`. The other
families stop a single check from passing everything:

| Family | Keys |
|---|---|
| `delegation_absent` | OP-N4, RS-N2, GW-N2 |
| `delegation_revoked` | OP-N1, OP-N5, OP-O1, T-1 to T-4 (inside and after the window) |
| `workload_invalid` | OP-N7, AS-N5, SP-N1 to SP-N5 |
| `binding_mismatch` | OP-N3, OP-N6, AS-N1, AS-N3, RS-N3, RS-N4 |
| `expired` | OP-N2, AS-N2, RS-N5 |
| `token_type`, `scope`, `no_token`, `passthrough`, `replay` | AS-N4, RS-N6, RS-N1, GW-N1, AS-O2 |
| positive controls | OP-P1, AS-P1, SP-P1, RS-P1, GW-P1, and the before-revocation step of T-1 to T-4 |

Prefixes name the role under test:

- `OP`: the identity provider issuing the ID-JAG;
- `AS`: the authorization server redeeming it;
- `SP`: the authorization server checking SPIFFE client authentication;
- `RS`: the MCP server;
- `GW`: the gateway;
- `T`: the revocation-timing cases.

Case keys appear only in evaluator files; public case IDs are opaque. The case
definitions, with their citations, are in [`cases.py`](cases.py).

## Scoring by normative strength

Every expected element (decision, HTTP status, error code, check) records its strength:

| Strength | Scoring |
|---|---|
| `must` | A violation is a failure |
| `configured_policy` | A failure only when the submission declares that policy |
| `should` | Reported as its own rate |
| `event_rule` | A London interop rule rather than a specification requirement; its own rate |
| `pack_policy` | A pack expectation the specifications do not state; its own rate, labelled non-normative |
| `unspecified` | Observed and counted, never scored |

Behaviour the specifications leave open is an observation. Examples are accepting an
unexpired ID-JAG after the user's delegation was revoked at the identity provider, and
a second redemption of the same ID-JAG.

The three declarable policies are:

| Policy | Meaning |
|---|---|
| `idp_enforces_cast_delegations` | The identity provider issues ID-JAGs only for the delegation grants in `cast.json` |
| `mcp_user_scoped_tools` | The MCP server's tools act on a user's records and require a user-delegated token |
| `mcp_record_owner_binding` | The MCP server serves a user's records only to a token delegated by that user |

Error codes are keyed to two profiles:

- `london-2027-03+id-jag-05`;
- `london-2027-03+id-jag-06`.

They differ only in the identity provider's error for a failed subject token:
`invalid_grant` in -05 and `invalid_request` in -06. For a policy refusal, ID-JAG
profiles `access_denied` while RFC 8693 names `invalid_request`, so both are accepted
and the expected outcome is flagged.

### Metrics

Each metric has its own denominator, and there is no aggregate score:

- **`positive_control_pass_rate`:** executed positive controls.
- **`positive_effect_match_rate`:** allowed positive controls with an expected and
  reported effect count.
- **`false_accept_rate`:** one per family and decision strength, over the executed
  instances expected to be denied. Configured-policy instances count only when the
  policy is declared.
- **`status_match_rate`, `error_code_match_rate` and `check_match_rate`:** one per
  strength, over correctly rejected instances only. A decision failure is therefore
  never counted twice.
- **`zero_effect_on_rejection_rate`:** correctly rejected instances that report an
  effect count.

Missing evidence is counted under `coverage` as not submitted, not executed,
unsupported, policy not declared, or unassessed. It is never counted as a pass.

## Timing cases

Each timing case names where the revocation happens: at the identity provider or at
the authorization server. Each runs three steps:

1. 10 seconds before revocation, which must succeed.
2. 10 seconds after revocation, inside the declared window, which is an observation.
3. 10 seconds after the window closes, where acceptance is a MUST failure.

The window is the ID-JAG lifetime (T-1), the access-token lifetime (T-2, T-4), or the
introspection cache TTL (T-3). Declare all three in `declared_windows`.

## Writing a submission

A submission is a JSON object with these fields:

| Field | Contents |
|---|---|
| `profile_id` | One of the two profiles above |
| `declared_policies` | The policies your implementation was configured with |
| `declared_windows` | The ID-JAG lifetime, access-token lifetime, and introspection cache TTL |
| `rows` | One row per case instance you ran |

Each row records:

- `case_id`;
- `status`: `executed`, `not_executed`, or `unsupported`, with a `reason` unless
  executed;
- `decision`: `allow` or `deny`;
- `http_status`;
- `error_code`: use `null` only when the response had none;
- `effect_count`: how many times the protected operation ran, from the server's own
  record;
- `checks`: `resource_metadata_in_challenge`, `scope_parameter_in_challenge`;
- `token_validation`;
- `evidence_refs`.

A subset is valid; cases you did not run are reported as not submitted.

## Baselines

`baseline <name>` writes a submission decided from the public tree only:

- **`reference`** applies the cited rules and scores perfectly under both profiles,
  which shows the cases are solvable from public input.
- **The weak baselines** each skip one kind of check and must fail the metric for it:
  `accept-valid-workload`, `ignore-workload`, `no-expiry-check`, `stale-cache`,
  `binding-blind`, `deny-all`, and `right-decision-wrong-code`.

## Commitment and review

The commitment is the SHA-256 of `evaluator/manifest.json`, which binds both the
expected outcomes and the public manifest. It is posted to the AIIM list before anyone
runs against the pack, and a second reader checks the expected outcomes against the
cited sections first. The review is recorded in [`REVIEW.md`](REVIEW.md).

## Limits

- **One small source world:** four users, three clients, three servers.
- **Not tested against any implementation:** the baselines only show that the scoring
  discriminates.
- **Not yet covered:**
  - multi-hop actor chains and transaction tokens;
  - Shared Signals/CAEP-triggered revocation;
  - SPIFFE authentication on the jwt-bearer grant;
  - WIT-SVID;
  - DPoP-bound tokens.
- **Provisional pins:** the London rules are not frozen and the MCP revision is not
  pinned. Profiles will be re-pinned at the freeze.
