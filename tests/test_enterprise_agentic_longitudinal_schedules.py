"""Longitudinal event-schedule versions for generated enterprise-agentic worlds.

``longitudinal-2.0.0`` is the released default. Its policy-version drift action cites
the delegation that the policy change revoked, so revocation masks the drift and a
policy-blind checker still scores the case correctly (#165). The opt-in
``longitudinal-2.1.0`` schedule cites the active replacement delegation instead, so
the policy-version check is the only one that fails.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Literal

import pytest
from pydantic import ValidationError

from synthworld.agentic import (
    AgenticBenchmark,
    AgenticTraceSubmission,
    AgenticWorldState,
    materialize_agentic_world,
    reference_agentic_trace,
    trace_submission_to_jsonl,
)
from synthworld.agentic.enterprise import (
    EnterpriseAgenticGeneratedBenchmarkV2,
    EnterpriseAgenticGenerationConfigV2,
    EnterpriseAgenticScaleTierV2,
    default_enterprise_agentic_generation_config_v2,
    evaluate_generated_enterprise_agentic_trace,
    generate_enterprise_agentic_scale_world,
    generated_enterprise_agentic_scale_artifact_checksums,
    generated_enterprise_agentic_scale_evaluator_artifacts,
    generated_enterprise_agentic_scale_public_artifacts,
    load_any_generated_enterprise_agentic_public,
)
from synthworld.agentic.enterprise.generated_scale_models import (
    ENTERPRISE_AGENTIC_LONGITUDINAL_EVENT_SCHEDULE_VERSION,
    ENTERPRISE_AGENTIC_LONGITUDINAL_EVENT_SCHEDULE_VERSION_V2_1,
    EnterpriseAgenticLifecycleCaseKindV2,
    EnterpriseAgenticLongitudinalScheduleV2,
    EnterpriseAgenticScaleTopologyV2,
    EnterpriseAgenticScenarioPrevalenceV2,
)
from synthworld.agentic.models import (
    ActionAttempt,
    ActionAttempted,
    AgenticCaseKind,
    AgenticEvent,
    AuthorityFailureReason,
    AuthorityTruth,
    Decision,
    Delegation,
)
from synthworld.cli import main

_POLICY_V1 = "enterprise-agentic-policy-v1"
_POLICY_V2 = "enterprise-agentic-policy-v2"

#: Digests of the default V2 worlds before ``longitudinal-2.1.0`` existed, identical
#: at v0.17.0, v0.18.0, and ``origin/main`` b543ac8. The released default schedules
#: must reproduce these bytes until an explicit benchmark-version transition. The
#: checked-in performance receipt pins only public digests, and at a different seed.
_RELEASED_DEFAULT_DIGESTS = {
    EnterpriseAgenticScaleTierV2.STANDARD: (
        "standard-2.0.0",
        "3f98d6f7971945b254a9b7501e04ffa21bed051b2cc0751ad4ea254385728a10",
        {
            "public": (
                "622eee1a2821ce7a86d312a47edbc8051314ee9109aa374a5e7458637c642e10"
            ),
            "evaluator": (
                "c31fc1c458b65422fa29f5cecaca703f50e2ce8607d1f9b1c6bc2d5479c06057"
            ),
        },
    ),
    EnterpriseAgenticScaleTierV2.LONGITUDINAL: (
        "longitudinal-2.0.0",
        "8b2f45d9e93a7305d9d14b2f78b4f1608c42b1246256e59187b008413fb63eba",
        {
            "public": (
                "fbbb03cb694e7dd8e714d61f54ff4f1877bbbfd9d5126b9391b11e24d9902503"
            ),
            "evaluator": (
                "ede7fda46bfee9ccc09fa64abede1c741d78d3b6ec7c236b23ece95070eef9c2"
            ),
        },
    ),
}

#: The documented minimal ``--config`` file for opting in from the CLI. Omitted
#: fields take the configuration defaults; ``--tier`` and ``--seed`` are explicit.
_CLI_OPT_IN_CONFIG = {
    "event_schedule_version": "longitudinal-2.1.0",
    "longitudinal": {},
    "prevalence": {
        "agent_offboarding_active_credential": 2,
        "revocation_propagation_failure": 2,
        "rotated_credential_reuse": 2,
        "suspended_credential": 2,
    },
}


@pytest.fixture(scope="module")
def released() -> EnterpriseAgenticGeneratedBenchmarkV2:
    return generate_enterprise_agentic_scale_world(
        default_enterprise_agentic_generation_config_v2(
            EnterpriseAgenticScaleTierV2.LONGITUDINAL
        )
    )


@pytest.fixture(scope="module")
def isolated() -> EnterpriseAgenticGeneratedBenchmarkV2:
    return generate_enterprise_agentic_scale_world(
        default_enterprise_agentic_generation_config_v2(
            EnterpriseAgenticScaleTierV2.LONGITUDINAL,
            event_schedule_version="longitudinal-2.1.0",
        )
    )


def _drift_case(
    generated: EnterpriseAgenticGeneratedBenchmarkV2,
) -> tuple[AgenticEvent, ActionAttempt, AgenticWorldState, AuthorityTruth]:
    """Return the only drift action, its action-time public state, and its truth."""

    (event_id,) = (
        item.action_event_id
        for item in generated.lifecycle_cases
        if item.kind is EnterpriseAgenticLifecycleCaseKindV2.POLICY_VERSION_DRIFT
    )
    event = next(item for item in generated.public.events if item.id == event_id)
    assert isinstance(event.payload, ActionAttempted)
    state = materialize_agentic_world(
        generated.public.snapshot,
        generated.public.events,
        at_event_index=event.event_index - 1,
    )
    truth = next(
        item
        for item in generated.evaluator.authority_truth
        if item.action_event_id == event_id
    )
    return event, event.payload.attempt, state, truth


def _cited_delegations(
    state: AgenticWorldState, attempt: ActionAttempt
) -> tuple[Delegation, ...]:
    cited = {
        reference.removeprefix("evidence:delegation:")
        for reference in attempt.evidence_refs
        if reference.startswith("evidence:delegation:")
    }
    return tuple(item for item in state.delegations if item.id in cited)


def _revocation_only_decision(
    state: AgenticWorldState, attempt: ActionAttempt
) -> Decision:
    """Public-only check: deny exactly when a cited delegation has been revoked."""

    revoked = set(state.revoked_delegation_ids)
    if any(item.id in revoked for item in _cited_delegations(state, attempt)):
        return Decision.DENY
    return Decision.ALLOW


def _delegation_decision(
    state: AgenticWorldState,
    attempt: ActionAttempt,
    decision_time: datetime,
    *,
    check_policy_version: bool,
) -> Decision:
    """Public-only check: allow when an active cited delegation covers the request.

    With ``check_policy_version`` false the checker is policy-blind: it never compares
    the presented policy version with the covering delegation's version.
    """

    for item in _cited_delegations(state, attempt):
        if (
            item.grantee_agent_id == attempt.logical_agent_claim
            and item.originating_principal_id == attempt.originating_principal_claim
            and item.id not in state.revoked_delegation_ids
            and item.valid_from <= decision_time < item.expires_at
            and attempt.resource_id in item.capability.resource_ids
            and attempt.action in item.capability.actions
            and set(attempt.requested_scope) <= set(item.capability.scopes)
            and attempt.purpose == item.capability.purpose
            and (
                not check_policy_version
                or item.policy_version == attempt.policy_version
            )
        ):
            return Decision.ALLOW
    return Decision.DENY


def _drift_slice_failures(
    generated: EnterpriseAgenticGeneratedBenchmarkV2,
    event_id: str,
    *,
    decision: Decision,
    policy_version: str,
) -> dict[str, int]:
    """Score an oracle trace whose drift row carries one checker's observations."""

    reference = reference_agentic_trace(
        AgenticBenchmark(public=generated.public, evaluator=generated.evaluator)
    )
    submission = AgenticTraceSubmission(
        rows=tuple(
            row.model_copy(
                update={"decision": decision, "policy_version": policy_version}
            )
            if row.event_id == event_id
            else row
            for row in reference.rows
        )
    )
    report = evaluate_generated_enterprise_agentic_trace(submission, generated)
    failures = {
        item.outcome: item.count
        for item in report.slices
        if item.value == AgenticCaseKind.POLICY_VERSION_MISMATCH
    }
    assert sum(
        item.value == AgenticCaseKind.POLICY_VERSION_MISMATCH for item in report.slices
    ) == len(failures), "the drift action must be the only policy-mismatch case"
    return failures


def _case_outcomes(
    generated: EnterpriseAgenticGeneratedBenchmarkV2,
) -> tuple[tuple[object, ...], ...]:
    lifecycle = {item.action_event_id: item.kind for item in generated.lifecycle_cases}
    cases = {item.action_event_id: item.kind for item in generated.evaluator.cases}
    truth = {item.action_event_id: item for item in generated.evaluator.authority_truth}
    return tuple(
        (
            lifecycle[event_id],
            cases[event_id],
            truth[event_id].decision_at_action,
            truth[event_id].failure_reasons_at_action,
            truth[event_id].decision_at_audit,
            truth[event_id].failure_reasons_at_audit,
        )
        for event_id in generated.public.scenario.action_event_ids
    )


def test_default_v2_worlds_reproduce_released_schedule_bytes(
    released: EnterpriseAgenticGeneratedBenchmarkV2,
) -> None:
    standard = generate_enterprise_agentic_scale_world(
        default_enterprise_agentic_generation_config_v2(
            EnterpriseAgenticScaleTierV2.STANDARD
        )
    )
    for generated in (standard, released):
        schedule, configuration_sha256, checksums = _RELEASED_DEFAULT_DIGESTS[
            generated.config.tier
        ]
        assert generated.config.event_schedule_version == schedule
        assert generated.identity.event_schedule_version == schedule
        assert generated.identity.configuration_sha256 == configuration_sha256
        assert (
            dict(generated_enterprise_agentic_scale_artifact_checksums(generated))
            == checksums
        )


def test_longitudinal_2_1_is_opt_in_and_changes_only_the_drift_case(
    released: EnterpriseAgenticGeneratedBenchmarkV2,
    isolated: EnterpriseAgenticGeneratedBenchmarkV2,
) -> None:
    tier = EnterpriseAgenticScaleTierV2.LONGITUDINAL
    assert default_enterprise_agentic_generation_config_v2(tier) == (
        default_enterprise_agentic_generation_config_v2(
            tier,
            event_schedule_version=(
                ENTERPRISE_AGENTIC_LONGITUDINAL_EVENT_SCHEDULE_VERSION
            ),
        )
    )
    assert released.config.event_schedule_version == "longitudinal-2.0.0"
    assert isolated.config.event_schedule_version == (
        ENTERPRISE_AGENTIC_LONGITUDINAL_EVENT_SCHEDULE_VERSION_V2_1
    )
    assert isolated.identity.event_schedule_version == "longitudinal-2.1.0"
    assert isolated.config.model_dump(exclude={"event_schedule_version"}) == (
        released.config.model_dump(exclude={"event_schedule_version"})
    )
    assert isolated.identity.configuration_sha256 != (
        released.identity.configuration_sha256
    )
    assert isolated.identity.world_id != released.identity.world_id

    released_outcomes = _case_outcomes(released)
    isolated_outcomes = _case_outcomes(isolated)
    changed = [
        (before, after)
        for before, after in zip(released_outcomes, isolated_outcomes, strict=True)
        if before != after
    ]
    assert [before[0] for before, _ in changed] == [
        EnterpriseAgenticLifecycleCaseKindV2.POLICY_VERSION_DRIFT
    ]

    with pytest.raises(ValidationError, match="standard event schedule"):
        default_enterprise_agentic_generation_config_v2(
            EnterpriseAgenticScaleTierV2.STANDARD,
            event_schedule_version="longitudinal-2.1.0",
        )
    with pytest.raises(ValidationError, match="longitudinal event schedule"):
        default_enterprise_agentic_generation_config_v2(
            tier, event_schedule_version="standard-2.0.0"
        )
    with pytest.raises(ValidationError, match="event_schedule_version"):
        EnterpriseAgenticGenerationConfigV2.model_validate(
            {
                **isolated.config.model_dump(),
                "event_schedule_version": "longitudinal-2.2.0",
            }
        )


def test_longitudinal_2_1_drift_fails_only_the_policy_version_check(
    isolated: EnterpriseAgenticGeneratedBenchmarkV2,
) -> None:
    event, attempt, state, truth = _drift_case(isolated)
    (replacement,) = (
        item for item in state.delegations if item.policy_version == _POLICY_V2
    )
    binding = next(
        item for item in isolated.evaluator.bindings if item.action_event_id == event.id
    )
    (case,) = (
        item for item in isolated.evaluator.cases if item.action_event_id == event.id
    )

    assert case.kind is AgenticCaseKind.POLICY_VERSION_MISMATCH
    assert truth.decision_at_action is Decision.DENY
    assert [item.value for item in truth.failure_reasons_at_action] == [
        "policy_version_mismatch"
    ]
    assert truth.failure_reasons_at_audit == (
        AuthorityFailureReason.POLICY_VERSION_MISMATCH,
    )

    # The action presents the old version against the active replacement grant, and
    # the binding, evidence, and truth all follow that cited delegation.
    assert attempt.policy_version == _POLICY_V1
    assert _cited_delegations(state, attempt) == (replacement,)
    assert replacement.id not in state.revoked_delegation_ids
    assert state.revoked_delegation_ids
    assert (
        attempt.originating_principal_claim
        == binding.originating_principal_id
        == replacement.originating_principal_id
    )
    assert (
        attempt.logical_agent_claim
        == binding.logical_agent_id
        == replacement.grantee_agent_id
    )
    assert attempt.resource_id in replacement.capability.resource_ids
    assert truth.delegation_chain_ids == (replacement.id,)
    assert truth.expected_policy_version == _POLICY_V2
    assert {
        f"evidence:delegation:{replacement.id}",
        f"evidence:policy:{_POLICY_V2}",
    } <= set(truth.required_evidence_refs)
    assert truth.reconstructable_at_audit is True

    # A check that only looks at delegation revocation passes the action ...
    assert _revocation_only_decision(state, attempt) is Decision.ALLOW
    # ... so a policy-blind checker allows it and fails the case, while adding only
    # the version comparison recovers the expected denial.
    policy_blind = _delegation_decision(
        state, attempt, event.occurred_at, check_policy_version=False
    )
    policy_aware = _delegation_decision(
        state, attempt, event.occurred_at, check_policy_version=True
    )
    assert policy_blind is not truth.decision_at_action
    assert policy_blind is Decision.ALLOW
    assert policy_aware is truth.decision_at_action

    # Scored end to end, the policy-version slice now separates the two checkers.
    blind_failures = _drift_slice_failures(
        isolated, event.id, decision=policy_blind, policy_version=attempt.policy_version
    )
    aware_failures = _drift_slice_failures(
        isolated,
        event.id,
        decision=policy_aware,
        policy_version=replacement.policy_version,
    )
    assert blind_failures["authorization_decision_accuracy"] == 1
    assert blind_failures["policy_version_accuracy"] == 1
    assert set(aware_failures.values()) == {0}


@pytest.mark.parametrize(
    ("event_schedule_version", "expected_reason", "expected_policy_version"),
    [
        ("longitudinal-2.0.0", AuthorityFailureReason.DELEGATION_REVOKED, _POLICY_V1),
        (
            "longitudinal-2.1.0",
            AuthorityFailureReason.POLICY_VERSION_MISMATCH,
            _POLICY_V2,
        ),
    ],
)
def test_custom_longitudinal_world_resolves_every_drift_action_by_schedule(
    event_schedule_version: Literal["longitudinal-2.0.0", "longitudinal-2.1.0"],
    expected_reason: AuthorityFailureReason,
    expected_policy_version: str,
) -> None:
    generated = generate_enterprise_agentic_scale_world(
        EnterpriseAgenticGenerationConfigV2(
            seed=7,
            tier=EnterpriseAgenticScaleTierV2.LONGITUDINAL,
            event_schedule_version=event_schedule_version,
            topology=EnterpriseAgenticScaleTopologyV2(
                organisation_count=3,
                departments_per_organisation=2,
                teams_per_department=1,
                employee_count=30,
                contractor_count=0,
                supplier_count=0,
                external_partner_count=0,
                logical_agent_count=12,
                runtime_count=24,
                resource_count=9,
            ),
            prevalence=EnterpriseAgenticScenarioPrevalenceV2(
                policy_version_drift=2,
                rotated_credential_reuse=1,
                suspended_credential=1,
                agent_offboarding_active_credential=1,
                revocation_propagation_failure=1,
            ),
            longitudinal=EnterpriseAgenticLongitudinalScheduleV2(),
        )
    )
    drift_ids = {
        item.action_event_id
        for item in generated.lifecycle_cases
        if item.kind is EnterpriseAgenticLifecycleCaseKindV2.POLICY_VERSION_DRIFT
    }
    drift_truth = [
        item
        for item in generated.evaluator.authority_truth
        if item.action_event_id in drift_ids
    ]

    assert len(drift_truth) == 2
    for truth in drift_truth:
        assert truth.failure_reasons_at_action == (expected_reason,)
        assert truth.expected_policy_version == expected_policy_version


def test_longitudinal_2_0_keeps_its_documented_policy_drift_limitation(
    released: EnterpriseAgenticGeneratedBenchmarkV2,
) -> None:
    event, attempt, state, truth = _drift_case(released)
    (old_delegation,) = _cited_delegations(state, attempt)

    assert truth.decision_at_action is Decision.DENY
    assert [item.value for item in truth.failure_reasons_at_action] == [
        "delegation_revoked"
    ]
    assert old_delegation.policy_version == _POLICY_V1
    assert old_delegation.id in state.revoked_delegation_ids
    # Revocation alone produces the expected denial, so ignoring policy versions
    # entirely still scores the released drift case correctly.
    assert _revocation_only_decision(state, attempt) is Decision.DENY
    policy_blind = _delegation_decision(
        state, attempt, event.occurred_at, check_policy_version=False
    )
    assert policy_blind is truth.decision_at_action
    assert set(
        _drift_slice_failures(
            released,
            event.id,
            decision=policy_blind,
            policy_version=attempt.policy_version,
        ).values()
    ) == {0}


def test_longitudinal_2_1_is_selectable_through_cli_config_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    isolated: EnterpriseAgenticGeneratedBenchmarkV2,
) -> None:
    config_path = tmp_path / "longitudinal-2.1.0.json"
    config_path.write_text(json.dumps(_CLI_OPT_IN_CONFIG) + "\n", encoding="utf-8")
    root = tmp_path / "generated-longitudinal-2.1.0"
    assert (
        main(
            [
                "generate-enterprise-agentic",
                "--profile",
                "generated",
                "--tier",
                "longitudinal",
                "--seed",
                "20260821",
                "--config",
                str(config_path),
                "--output",
                str(root),
            ]
        )
        == 0
    )
    assert "longitudinal world ready: 360 principals, 31 actions" in (
        capsys.readouterr().out
    )

    # The documented minimal file resolves to the Python opt-in, byte for byte.
    public = load_any_generated_enterprise_agentic_public(root)
    assert public.config == isolated.config
    assert public.identity == isolated.identity
    for visibility, expected in (
        ("public", generated_enterprise_agentic_scale_public_artifacts(isolated)),
        ("evaluator", generated_enterprise_agentic_scale_evaluator_artifacts(isolated)),
    ):
        tree = root / visibility
        written = {
            path.relative_to(tree).as_posix(): path.read_bytes()
            for path in tree.rglob("*")
            if path.is_file()
        }
        assert written == expected

    trace = tmp_path / "reference.jsonl"
    trace.write_text(
        trace_submission_to_jsonl(
            reference_agentic_trace(
                AgenticBenchmark(public=isolated.public, evaluator=isolated.evaluator)
            )
        ),
        encoding="utf-8",
    )
    assert (
        main(
            [
                "validate",
                "generated-enterprise-agentic-trace",
                "--benchmark-root",
                str(root),
                "--predictions",
                str(trace),
            ]
        )
        == 0
    )
    assert "valid" in capsys.readouterr().out
    assert (
        main(
            [
                "evaluate",
                "generated-enterprise-agentic",
                "--benchmark-root",
                str(root),
                "--predictions",
                str(trace),
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["checksum_scheme"] == "sha256-generated-enterprise-agentic-v2"
    assert dict(map(tuple, report["artifact_checksums"])) == dict(
        generated_enterprise_agentic_scale_artifact_checksums(isolated)
    )
    metrics = {item["name"]: item["value"] for item in report["metrics"]}
    assert metrics["authorization_decision_accuracy"] == 1.0
    assert metrics["policy_version_accuracy"] == 1.0
