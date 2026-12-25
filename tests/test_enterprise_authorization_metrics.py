"""Public-cell keyed composed enterprise authorization scoring."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import pytest
from pydantic import ValidationError

from synthworld.enterprise.authorization.metrics import (
    AuthorizationScoredDimension,
    EnterpriseAuthorizationCellPredictionV1,
    EnterpriseAuthorizationEvaluatedSystemV1,
    EnterpriseAuthorizationEvaluationScopeV1,
    EnterpriseAuthorizationExecutionMetadataV1,
    EnterpriseAuthorizationMechanismPredictionV1,
    EnterpriseAuthorizationMetricsV1,
    EnterpriseAuthorizationPredictionV1,
    EnterpriseAuthorizationScopeCellV1,
    _accuracy,
    evaluate_enterprise_authorization,
    perfect_enterprise_authorization_prediction,
)
from synthworld.enterprise.authorization.reference import (
    reference_enterprise_authorization_inputs,
)
from synthworld.enterprise.authorization_common import MechanismOutcome
from synthworld.enterprise.canonical import canonical_json_bytes, synthetic_digest
from synthworld.enterprise.rbac.common import (
    AuthorizationDecision,
    BindingStatus,
    LifecycleStatus,
)


def _execution() -> EnterpriseAuthorizationExecutionMetadataV1:
    return EnterpriseAuthorizationExecutionMetadataV1(
        synthworld_package_version="0.15.0",
        adapter_name="reference-adapter",
        adapter_version="1.0.0",
        system_name="reference-authorizer",
        system_version="1.0.0",
        policy_name="reference-composition",
        policy_version="1.0.0",
        policy_sha256="0" * 64,
    )


def _prediction() -> EnterpriseAuthorizationPredictionV1:
    reference = reference_enterprise_authorization_inputs()
    return perfect_enterprise_authorization_prediction(
        reference.access_state,
        scope=reference.evaluation_scope,
        execution=_execution(),
    )


def _evaluate(
    prediction: EnterpriseAuthorizationPredictionV1,
    *,
    scope: EnterpriseAuthorizationEvaluationScopeV1 | None = None,
) -> EnterpriseAuthorizationMetricsV1:
    reference = reference_enterprise_authorization_inputs()
    return evaluate_enterprise_authorization(
        scope=scope or reference.evaluation_scope,
        truth=reference.access_state,
        predictions=prediction,
    )


def _scope_with_dimension(
    scope: EnterpriseAuthorizationEvaluationScopeV1,
    cell_id: str,
    dimension: AuthorizationScoredDimension,
) -> EnterpriseAuthorizationEvaluationScopeV1:
    return scope.model_copy(
        update={
            "cells": tuple(
                item.model_copy(
                    update={"scored_dimensions": (*item.scored_dimensions, dimension)}
                )
                if item.cell_id == cell_id
                else item
                for item in scope.cells
            )
        }
    )


def _metrics(report: EnterpriseAuthorizationMetricsV1) -> dict[str, float | None]:
    return {f"{item.family}.{item.name}": item.value for item in report.metrics}


def _required_value(values: dict[str, float | None], name: str) -> float:
    value = values[name]
    assert value is not None
    return value


def _replace_cell(
    prediction: EnterpriseAuthorizationPredictionV1,
    cell_id: str,
    transform: Callable[
        [EnterpriseAuthorizationCellPredictionV1],
        EnterpriseAuthorizationCellPredictionV1,
    ],
) -> EnterpriseAuthorizationPredictionV1:
    return prediction.model_copy(
        update={
            "cells": tuple(
                transform(item) if item.cell_id == cell_id else item
                for item in prediction.cells
            )
        }
    )


def _opposite(decision: AuthorizationDecision) -> AuthorizationDecision:
    return (
        AuthorizationDecision.DENY
        if decision is AuthorizationDecision.ALLOW
        else AuthorizationDecision.ALLOW
    )


def _opposite_outcome(outcome: MechanismOutcome) -> MechanismOutcome:
    return (
        MechanismOutcome.DENY
        if outcome is MechanismOutcome.ALLOW
        else MechanismOutcome.ALLOW
    )


def test_perfect_composed_prediction_reports_independent_metrics_and_bindings() -> None:
    truth = reference_enterprise_authorization_inputs().access_state
    prediction = _prediction()
    report = _evaluate(prediction)
    values = _metrics(report)

    assert set(values) == {
        "abac.abac_outcome_accuracy",
        "binding.applicable_binding_status_accuracy",
        "binding.binding_status_accuracy",
        "composed.effective_decision_accuracy",
        "composed.final_decision_accuracy",
        "conflict.conflict_resolution_accuracy",
        "conflict.policy_conflict_detection_accuracy",
        "lifecycle.applicable_lifecycle_status_accuracy",
        "lifecycle.lifecycle_status_accuracy",
        "mechanism.mechanism_outcome_exact_match_rate",
        "mechanism.profile_mechanism_inventory_exact_match_rate",
        "rbac.rbac_outcome_accuracy",
        "rebac.rebac_outcome_accuracy",
        "runtime_gate.runtime_gate_decision_accuracy",
    }
    assert all(
        value == 1.0
        for name, value in values.items()
        if name
        not in {
            "binding.binding_status_accuracy",
            "binding.applicable_binding_status_accuracy",
            "runtime_gate.runtime_gate_decision_accuracy",
        }
    )
    assert values["binding.binding_status_accuracy"] is None
    assert values["binding.applicable_binding_status_accuracy"] is None
    assert values["runtime_gate.runtime_gate_decision_accuracy"] is None
    metric_by_name = {f"{item.family}.{item.name}": item for item in report.metrics}
    assert metric_by_name["composed.final_decision_accuracy"].denominator == 14
    assert metric_by_name["binding.binding_status_accuracy"].denominator == 0
    assert (
        report.identity_access_universe_digest == truth.identity_access_universe_digest
    )
    assert report.evaluation_corpus_digest == truth.evaluation_corpus_digest
    assert report.composition_digest == truth.composition_digest
    assert report.authorization_kernel_digest == truth.authorization_kernel_digest
    assert report.access_state_digest == synthetic_digest(canonical_json_bytes(truth))
    assert report.prediction_digest == synthetic_digest(
        canonical_json_bytes(prediction)
    )
    assert report.evaluated_system.system_name == "reference-authorizer"
    assert report.evaluation_scope_schema_version == "1.0.0"
    assert report.access_state_schema_version == "1.0.0"
    assert report.prediction_schema_version == "1.0.0"
    assert "aggregate" not in EnterpriseAuthorizationMetricsV1.model_fields
    metric_names = {item.name for item in report.metrics}
    assert not any(
        marker in name
        for name in metric_names
        for marker in ("intended", "path", "predicate", "ssd", "dsd")
    )
    assert canonical_json_bytes(_evaluate(prediction)) == canonical_json_bytes(report)


def test_gate_applicability_is_judged_independently_per_dimension() -> None:
    # The reference compiler marks both gates not_applicable together, so only a
    # hand-built truth with one gate applicable and the other not can show that each
    # applicable-only metric filters on its own gate rather than the other one.
    reference = reference_enterprise_authorization_inputs()
    chosen = next(
        item
        for item in reference.access_state.cells
        if item.binding_status is not BindingStatus.NOT_APPLICABLE
        and item.lifecycle_status is not LifecycleStatus.NOT_APPLICABLE
    )
    scope = reference.evaluation_scope.model_copy(
        update={
            "cells": tuple(
                item.model_copy(
                    update={
                        "scored_dimensions": tuple(
                            dict.fromkeys(
                                (
                                    *item.scored_dimensions,
                                    AuthorizationScoredDimension.BINDING_STATUS,
                                    AuthorizationScoredDimension.LIFECYCLE_STATUS,
                                )
                            )
                        )
                    }
                )
                if item.cell_id == chosen.cell_id
                else item
                for item in reference.evaluation_scope.cells
            )
        }
    )

    def counts(
        not_applicable: dict[str, object], wrong_field: str
    ) -> dict[str, tuple[float, float]]:
        truth = reference.access_state.model_copy(
            update={
                "cells": tuple(
                    item.model_copy(update=not_applicable)
                    if item.cell_id == chosen.cell_id
                    else item
                    for item in reference.access_state.cells
                )
            }
        )
        prediction = _replace_cell(
            perfect_enterprise_authorization_prediction(
                truth, scope=scope, execution=_execution()
            ),
            chosen.cell_id,
            lambda item: item.model_copy(update={wrong_field: None}),
        )
        report = evaluate_enterprise_authorization(
            scope=scope, truth=truth, predictions=prediction
        )
        return {
            f"{item.family}.{item.name}": (item.numerator, item.denominator)
            for item in report.metrics
        }

    lifecycle_cells = sum(
        AuthorizationScoredDimension.LIFECYCLE_STATUS in item.scored_dimensions
        for item in scope.cells
    )

    binding_only = counts(
        {"lifecycle_status": LifecycleStatus.NOT_APPLICABLE}, "binding_status"
    )
    assert binding_only["binding.applicable_binding_status_accuracy"] == (0, 1)
    assert binding_only["lifecycle.applicable_lifecycle_status_accuracy"] == (
        lifecycle_cells - 1,
        lifecycle_cells - 1,
    )
    assert binding_only["lifecycle.lifecycle_status_accuracy"] == (
        lifecycle_cells,
        lifecycle_cells,
    )

    lifecycle_only = counts(
        {"binding_status": BindingStatus.NOT_APPLICABLE}, "lifecycle_status"
    )
    assert lifecycle_only["binding.applicable_binding_status_accuracy"] == (0, 0)
    assert lifecycle_only["binding.binding_status_accuracy"] == (1, 1)
    assert lifecycle_only["lifecycle.applicable_lifecycle_status_accuracy"] == (
        lifecycle_cells - 1,
        lifecycle_cells,
    )


def test_gate_metrics_separate_scope_selection_from_applicability() -> None:
    reference = reference_enterprise_authorization_inputs()
    applicable_binding = next(
        item
        for item in reference.access_state.cells
        if item.binding_status is not BindingStatus.NOT_APPLICABLE
    )
    not_applicable_binding = next(
        item
        for item in reference.access_state.cells
        if item.binding_status is BindingStatus.NOT_APPLICABLE
    )
    applicable_lifecycle = next(
        item
        for item in reference.access_state.cells
        if item.lifecycle_status is not LifecycleStatus.NOT_APPLICABLE
    )
    not_applicable_lifecycle = next(
        item
        for item in reference.access_state.cells
        if item.lifecycle_status is LifecycleStatus.NOT_APPLICABLE
    )
    scope = reference.evaluation_scope
    for cell_id, dimension in (
        (applicable_binding.cell_id, AuthorizationScoredDimension.BINDING_STATUS),
        (not_applicable_binding.cell_id, AuthorizationScoredDimension.BINDING_STATUS),
        (
            not_applicable_lifecycle.cell_id,
            AuthorizationScoredDimension.LIFECYCLE_STATUS,
        ),
    ):
        scope = _scope_with_dimension(scope, cell_id, dimension)
    prediction = perfect_enterprise_authorization_prediction(
        reference.access_state,
        scope=scope,
        execution=_execution(),
    )

    report = _evaluate(prediction, scope=scope)
    metrics = {f"{item.family}.{item.name}": item for item in report.metrics}
    binding_all = metrics["binding.binding_status_accuracy"]
    binding_applicable = metrics["binding.applicable_binding_status_accuracy"]
    lifecycle_all = metrics["lifecycle.lifecycle_status_accuracy"]
    lifecycle_applicable = metrics["lifecycle.applicable_lifecycle_status_accuracy"]

    assert (binding_all.numerator, binding_all.denominator) == (2, 2)
    assert (binding_applicable.numerator, binding_applicable.denominator) == (1, 1)
    assert binding_all.denominator_meaning == (
        "scope-selected cells, including not_applicable binding status"
    )
    assert binding_applicable.denominator_meaning == (
        "scope-selected cells with an applicable binding gate"
    )
    assert (lifecycle_all.numerator, lifecycle_all.denominator) == (6, 6)
    assert (lifecycle_applicable.numerator, lifecycle_applicable.denominator) == (5, 5)
    assert lifecycle_all.denominator_meaning == (
        "scope-selected cells, including not_applicable lifecycle status"
    )
    assert lifecycle_applicable.denominator_meaning == (
        "scope-selected cells with an applicable lifecycle gate"
    )

    wrong_binding = _replace_cell(
        prediction,
        applicable_binding.cell_id,
        lambda item: item.model_copy(update={"binding_status": None}),
    )
    wrong_binding_metrics = _metrics(_evaluate(wrong_binding, scope=scope))
    assert wrong_binding_metrics["binding.binding_status_accuracy"] == 0.5
    assert wrong_binding_metrics["binding.applicable_binding_status_accuracy"] == 0.0

    wrong_lifecycle = _replace_cell(
        prediction,
        applicable_lifecycle.cell_id,
        lambda item: item.model_copy(update={"lifecycle_status": None}),
    )
    wrong_lifecycle_metrics = _metrics(_evaluate(wrong_lifecycle, scope=scope))
    assert wrong_lifecycle_metrics["lifecycle.lifecycle_status_accuracy"] == 5 / 6
    assert (
        wrong_lifecycle_metrics["lifecycle.applicable_lifecycle_status_accuracy"] == 0.8
    )

    applicable_only_scope = _scope_with_dimension(
        reference.evaluation_scope,
        applicable_binding.cell_id,
        AuthorizationScoredDimension.BINDING_STATUS,
    )
    applicable_only_prediction = perfect_enterprise_authorization_prediction(
        reference.access_state,
        scope=applicable_only_scope,
        execution=_execution(),
    )
    applicable_only_wrong = _replace_cell(
        applicable_only_prediction,
        applicable_binding.cell_id,
        lambda item: item.model_copy(update={"binding_status": None}),
    )
    before = _metrics(_evaluate(applicable_only_wrong, scope=applicable_only_scope))
    assert before["binding.applicable_binding_status_accuracy"] == 0.0
    assert before["binding.binding_status_accuracy"] == 0.0

    with_not_applicable_scope = _scope_with_dimension(
        applicable_only_scope,
        not_applicable_binding.cell_id,
        AuthorizationScoredDimension.BINDING_STATUS,
    )
    with_not_applicable_prediction = perfect_enterprise_authorization_prediction(
        reference.access_state,
        scope=with_not_applicable_scope,
        execution=_execution(),
    )
    with_not_applicable_wrong = _replace_cell(
        with_not_applicable_prediction,
        applicable_binding.cell_id,
        lambda item: item.model_copy(update={"binding_status": None}),
    )
    after = _metrics(
        _evaluate(with_not_applicable_wrong, scope=with_not_applicable_scope)
    )
    assert after["binding.applicable_binding_status_accuracy"] == 0.0
    assert after["binding.binding_status_accuracy"] == 0.5

    binding_only_not_applicable = _scope_with_dimension(
        reference.evaluation_scope,
        not_applicable_binding.cell_id,
        AuthorizationScoredDimension.BINDING_STATUS,
    )
    binding_only_prediction = perfect_enterprise_authorization_prediction(
        reference.access_state,
        scope=binding_only_not_applicable,
        execution=_execution(),
    )
    empty_applicable = {
        f"{item.family}.{item.name}": item
        for item in _evaluate(
            binding_only_prediction,
            scope=binding_only_not_applicable,
        ).metrics
    }["binding.applicable_binding_status_accuracy"]
    assert empty_applicable.denominator == 0
    assert empty_applicable.support == 0
    assert empty_applicable.value is None


def test_evaluated_system_preserves_operator_owned_metadata() -> None:
    prediction = _prediction()
    report = _evaluate(prediction)
    expected = prediction.execution.model_dump(mode="json")
    observed = report.evaluated_system.model_dump(mode="json")

    assert report.model_dump(mode="json")["synthetic"] is True
    assert observed == expected
    assert "synthetic" not in observed

    evaluated_system_schema = EnterpriseAuthorizationMetricsV1.model_json_schema()[
        "$defs"
    ]["EnterpriseAuthorizationEvaluatedSystemV1"]
    assert evaluated_system_schema["additionalProperties"] is False
    assert "synthetic" not in evaluated_system_schema["properties"]

    with pytest.raises(ValidationError):
        EnterpriseAuthorizationEvaluatedSystemV1(**{**expected, "synthetic": True})
    with pytest.raises(ValidationError):
        EnterpriseAuthorizationEvaluatedSystemV1(**{**expected, "system_name": ""})
    with pytest.raises(ValidationError):
        EnterpriseAuthorizationEvaluatedSystemV1(
            **{**expected, "policy_sha256": "not-a-digest"}
        )
    with pytest.raises(ValidationError):
        EnterpriseAuthorizationEvaluatedSystemV1(
            **{**expected, "system_name": b"external-authorizer"}
        )
    with pytest.raises(ValidationError, match="Instance is frozen"):
        report.evaluated_system.system_name = "changed"


def test_mechanism_and_composed_failures_remain_independently_visible() -> None:
    prediction = _prediction()
    rbac_cell = next(
        item for item in prediction.cells if item.mechanism_outcomes.rbac is not None
    )
    assert rbac_cell.mechanism_outcomes.rbac is not None
    wrong_rbac = _replace_cell(
        prediction,
        rbac_cell.cell_id,
        lambda item: item.model_copy(
            update={
                "mechanism_outcomes": item.mechanism_outcomes.model_copy(
                    update={
                        "rbac": _opposite_outcome(
                            cast(MechanismOutcome, rbac_cell.mechanism_outcomes.rbac)
                        )
                    }
                )
            }
        ),
    )
    values = _metrics(_evaluate(wrong_rbac))
    assert _required_value(values, "rbac.rbac_outcome_accuracy") < 1.0
    assert _required_value(values, "mechanism.mechanism_outcome_exact_match_rate") < 1.0
    assert values["composed.effective_decision_accuracy"] == 1.0
    assert values["composed.final_decision_accuracy"] == 1.0

    composed_cell = prediction.cells[0]
    assert composed_cell.effective_decision is not None
    wrong_effective = _replace_cell(
        prediction,
        composed_cell.cell_id,
        lambda item: item.model_copy(
            update={
                "effective_decision": _opposite(
                    cast(AuthorizationDecision, composed_cell.effective_decision)
                )
            }
        ),
    )
    effective_values = _metrics(_evaluate(wrong_effective))
    assert (
        _required_value(effective_values, "composed.effective_decision_accuracy") < 1.0
    )
    assert effective_values["composed.final_decision_accuracy"] == 1.0
    assert effective_values["mechanism.mechanism_outcome_exact_match_rate"] == 1.0

    final_cell = next(
        item for item in prediction.cells if item.final_decision is not None
    )
    wrong_final = _replace_cell(
        prediction,
        final_cell.cell_id,
        lambda item: item.model_copy(
            update={
                "final_decision": _opposite(
                    cast(AuthorizationDecision, final_cell.final_decision)
                )
            }
        ),
    )
    final_values = _metrics(_evaluate(wrong_final))
    assert _required_value(final_values, "composed.final_decision_accuracy") < 1.0
    assert final_values["composed.effective_decision_accuracy"] == 1.0


def test_rbac_only_submission_can_pass_rbac_but_fail_composed_authorization() -> None:
    prediction = _prediction()
    composed_deny = next(
        item
        for item in prediction.cells
        if item.mechanism_outcomes.rbac is MechanismOutcome.ALLOW
        and item.effective_decision is AuthorizationDecision.DENY
    )
    rbac_only = _replace_cell(
        prediction,
        composed_deny.cell_id,
        lambda item: item.model_copy(
            update={"effective_decision": AuthorizationDecision.ALLOW}
        ),
    )

    values = _metrics(_evaluate(rbac_only))
    assert values["rbac.rbac_outcome_accuracy"] == 1.0
    assert values["mechanism.mechanism_outcome_exact_match_rate"] == 1.0
    assert _required_value(values, "composed.effective_decision_accuracy") < 1.0


def test_conflict_inventory_binding_and_lifecycle_fail_independently() -> None:
    reference = reference_enterprise_authorization_inputs()
    truth = reference.access_state
    prediction = _prediction()
    conflicts = {item.cell_id: item for item in truth.policy_conflicts}
    conflict_cell = next(
        item for item in prediction.cells if conflicts[item.cell_id].actual_conflict
    )
    assert conflict_cell.policy_conflict is not None
    wrong_conflict = _replace_cell(
        prediction,
        conflict_cell.cell_id,
        lambda item: item.model_copy(
            update={"policy_conflict": not conflict_cell.policy_conflict}
        ),
    )
    conflict_values = _metrics(_evaluate(wrong_conflict))
    assert (
        _required_value(conflict_values, "conflict.policy_conflict_detection_accuracy")
        < 1.0
    )
    assert conflict_values["conflict.conflict_resolution_accuracy"] == 1.0

    rbac_only = next(
        item
        for item in prediction.cells
        if item.mechanism_outcomes.rbac is not None
        and item.mechanism_outcomes.abac is None
        and item.mechanism_outcomes.rebac is None
    )
    extra_mechanism = _replace_cell(
        prediction,
        rbac_only.cell_id,
        lambda item: item.model_copy(
            update={
                "mechanism_outcomes": item.mechanism_outcomes.model_copy(
                    update={"abac": MechanismOutcome.ALLOW}
                )
            }
        ),
    )
    inventory_values = _metrics(_evaluate(extra_mechanism))
    assert (
        _required_value(
            inventory_values,
            "mechanism.profile_mechanism_inventory_exact_match_rate",
        )
        < 1.0
    )
    assert inventory_values["composed.final_decision_accuracy"] == 1.0

    binding_truth_cell = next(
        item
        for item in truth.cells
        if item.binding_status is not BindingStatus.NOT_APPLICABLE
    )
    binding_cell = next(
        item for item in prediction.cells if item.cell_id == binding_truth_cell.cell_id
    )
    binding_scope = _scope_with_dimension(
        reference.evaluation_scope,
        binding_cell.cell_id,
        AuthorizationScoredDimension.BINDING_STATUS,
    )
    wrong_binding = _replace_cell(
        prediction.model_copy(
            update={
                "evaluation_scope_digest": synthetic_digest(
                    canonical_json_bytes(binding_scope)
                )
            }
        ),
        binding_cell.cell_id,
        lambda item: item.model_copy(update={"binding_status": None}),
    )
    binding_values = _metrics(_evaluate(wrong_binding, scope=binding_scope))
    assert _required_value(binding_values, "binding.binding_status_accuracy") < 1.0
    assert binding_values["composed.final_decision_accuracy"] == 1.0

    lifecycle_cell = next(
        item for item in prediction.cells if item.lifecycle_status is not None
    )
    wrong_lifecycle = _replace_cell(
        prediction,
        lifecycle_cell.cell_id,
        lambda item: item.model_copy(update={"lifecycle_status": None}),
    )
    lifecycle_values = _metrics(_evaluate(wrong_lifecycle))
    assert (
        _required_value(lifecycle_values, "lifecycle.lifecycle_status_accuracy") < 1.0
    )
    assert lifecycle_values["composed.final_decision_accuracy"] == 1.0


def test_binding_blind_counterfactual_fails_only_binding_dimension() -> None:
    """Exercise the scorer contract; issue #138 supplies the public case profile."""

    reference = reference_enterprise_authorization_inputs()
    binding_cell = next(
        item
        for item in reference.access_state.cells
        if item.binding_status is BindingStatus.MISMATCH
        and item.actual_mechanism_outcomes.rbac is MechanismOutcome.ALLOW
    )
    allowed_mechanisms = binding_cell.actual_mechanism_outcomes.model_copy(
        update={"abac": MechanismOutcome.ALLOW}
    )
    counterfactual_cell = binding_cell.model_copy(
        update={
            "actual_mechanism_outcomes": allowed_mechanisms,
            "effective_decision": AuthorizationDecision.ALLOW,
            "final_decision": AuthorizationDecision.DENY,
        }
    )
    counterfactual_truth = reference.access_state.model_copy(
        update={
            "cells": tuple(
                counterfactual_cell if item.cell_id == binding_cell.cell_id else item
                for item in reference.access_state.cells
            )
        }
    )
    scope = _scope_with_dimension(
        _scope_with_dimension(
            reference.evaluation_scope,
            binding_cell.cell_id,
            AuthorizationScoredDimension.FINAL_DECISION,
        ),
        binding_cell.cell_id,
        AuthorizationScoredDimension.BINDING_STATUS,
    )
    prediction = perfect_enterprise_authorization_prediction(
        counterfactual_truth,
        scope=scope,
        execution=_execution(),
    )
    binding_blind = _replace_cell(
        prediction,
        binding_cell.cell_id,
        lambda item: item.model_copy(
            update={"binding_status": BindingStatus.MATCHES_CANONICAL}
        ),
    )

    report = evaluate_enterprise_authorization(
        scope=scope,
        truth=counterfactual_truth,
        predictions=binding_blind,
    )
    values = _metrics(report)
    assert counterfactual_cell.effective_decision is AuthorizationDecision.ALLOW
    assert counterfactual_cell.final_decision is AuthorizationDecision.DENY
    assert _required_value(values, "binding.binding_status_accuracy") < 1.0
    assert values["composed.effective_decision_accuracy"] == 1.0
    assert values["composed.final_decision_accuracy"] == 1.0
    assert values["mechanism.mechanism_outcome_exact_match_rate"] == 1.0


@pytest.mark.parametrize(
    ("field", "message"),
    (
        ("identity_access_universe_digest", "prediction_universe_digest"),
        ("evaluation_corpus_digest", "prediction_corpus_digest"),
        ("composition_digest", "prediction_composition_digest"),
        ("authorization_kernel_digest", "prediction_kernel_digest"),
        ("evaluation_scope_digest", "prediction_scope_digest"),
    ),
)
def test_prediction_rejects_cross_artifact_bindings(field: str, message: str) -> None:
    truth = reference_enterprise_authorization_inputs().access_state
    prediction = _prediction().model_copy(
        update={field: synthetic_digest(b"another artifact\n")}
    )
    with pytest.raises(ValueError, match=message):
        evaluate_enterprise_authorization(
            scope=reference_enterprise_authorization_inputs().evaluation_scope,
            truth=truth,
            predictions=prediction,
        )


def test_prediction_requires_exact_unique_public_cell_inventory() -> None:
    prediction = _prediction()
    with pytest.raises(ValueError, match="cell_inventory_mismatch"):
        _evaluate(prediction.model_copy(update={"cells": prediction.cells[:-1]}))
    unknown = prediction.cells[0].model_copy(update={"cell_id": "unknown-cell"})
    with pytest.raises(ValueError, match="cell_inventory_mismatch"):
        _evaluate(
            prediction.model_copy(update={"cells": (unknown, *prediction.cells[1:])})
        )
    with pytest.raises(
        ValidationError, match="duplicate_enterprise_authorization_prediction_cell_id"
    ):
        EnterpriseAuthorizationPredictionV1(
            identity_access_universe_digest=prediction.identity_access_universe_digest,
            evaluation_corpus_digest=prediction.evaluation_corpus_digest,
            composition_digest=prediction.composition_digest,
            authorization_kernel_digest=prediction.authorization_kernel_digest,
            evaluation_scope_digest=prediction.evaluation_scope_digest,
            execution=prediction.execution,
            cells=(prediction.cells[0], prediction.cells[0]),
        )
    with pytest.raises(ValidationError, match="mechanism_prediction_empty"):
        EnterpriseAuthorizationMechanismPredictionV1()


def test_public_evaluation_scope_rejects_stale_ambiguous_or_duplicate_rows() -> None:
    reference = reference_enterprise_authorization_inputs()
    scope = reference.evaluation_scope
    prediction = _prediction()
    assert all(
        AuthorizationScoredDimension.BINDING_STATUS not in item.scored_dimensions
        for item in scope.cells
    )

    with pytest.raises(ValueError, match="scope_corpus_digest_mismatch"):
        evaluate_enterprise_authorization(
            scope=scope.model_copy(
                update={"evaluation_corpus_digest": synthetic_digest(b"stale\n")}
            ),
            truth=reference.access_state,
            predictions=prediction,
        )
    with pytest.raises(ValueError, match="scope_kernel_digest_mismatch"):
        evaluate_enterprise_authorization(
            scope=scope.model_copy(
                update={"authorization_kernel_digest": synthetic_digest(b"stale\n")}
            ),
            truth=reference.access_state,
            predictions=prediction,
        )
    with pytest.raises(ValueError, match="scope_cell_inventory_mismatch"):
        evaluate_enterprise_authorization(
            scope=scope.model_copy(update={"cells": scope.cells[:-1]}),
            truth=reference.access_state,
            predictions=prediction,
        )
    with pytest.raises(
        ValidationError, match="duplicate_authorization_scored_dimension"
    ):
        EnterpriseAuthorizationScopeCellV1(
            cell_id="cell",
            scored_dimensions=(
                AuthorizationScoredDimension.EFFECTIVE_DECISION,
                AuthorizationScoredDimension.EFFECTIVE_DECISION,
            ),
        )
    with pytest.raises(
        ValidationError, match="duplicate_enterprise_authorization_scope_cell_id"
    ):
        EnterpriseAuthorizationEvaluationScopeV1(
            evaluation_corpus_digest=scope.evaluation_corpus_digest,
            authorization_kernel_digest=scope.authorization_kernel_digest,
            cells=(scope.cells[0], scope.cells[0]),
        )


def test_nonempty_metric_guard_fails_closed() -> None:
    with pytest.raises(ValueError, match="requires nonempty selected coverage"):
        _accuracy(
            family="composed",
            name="required_accuracy",
            truth=(),
            predictions={},
            matches=lambda _expected, _observed: True,
            denominator_meaning="required rows",
            nonempty=True,
        )


def test_execution_metadata_and_result_metrics_remain_strict_and_canonical() -> None:
    with pytest.raises(ValidationError, match="policy_sha256"):
        EnterpriseAuthorizationExecutionMetadataV1(
            **{
                **_execution().model_dump(),
                "policy_sha256": "not-a-digest",
            }
        )
    report = _evaluate(_prediction())
    with pytest.raises(
        ValidationError, match="duplicate_composed_enterprise_authorization_metric_name"
    ):
        EnterpriseAuthorizationMetricsV1(
            evaluation_scope_schema_version=report.evaluation_scope_schema_version,
            access_state_schema_version=report.access_state_schema_version,
            prediction_schema_version=report.prediction_schema_version,
            identity_access_universe_digest=report.identity_access_universe_digest,
            evaluation_corpus_digest=report.evaluation_corpus_digest,
            composition_digest=report.composition_digest,
            authorization_kernel_digest=report.authorization_kernel_digest,
            evaluation_scope_digest=report.evaluation_scope_digest,
            access_state_digest=report.access_state_digest,
            prediction_digest=report.prediction_digest,
            evaluated_system=report.evaluated_system,
            metrics=(report.metrics[0], report.metrics[0]),
        )


def test_status_descriptions_match_scope_selected_cohorts() -> None:
    reference = reference_enterprise_authorization_inputs()
    report = _evaluate(_prediction())
    for name, dimension in (
        (
            "effective_decision_accuracy",
            AuthorizationScoredDimension.EFFECTIVE_DECISION,
        ),
        ("final_decision_accuracy", AuthorizationScoredDimension.FINAL_DECISION),
        (
            "policy_conflict_detection_accuracy",
            AuthorizationScoredDimension.POLICY_CONFLICT,
        ),
        ("binding_status_accuracy", AuthorizationScoredDimension.BINDING_STATUS),
        ("lifecycle_status_accuracy", AuthorizationScoredDimension.LIFECYCLE_STATUS),
    ):
        metric = next(item for item in report.metrics if item.name == name)
        selected = sum(
            dimension in cell.scored_dimensions
            for cell in reference.evaluation_scope.cells
        )
        assert metric.denominator == selected
        assert metric.numerator == selected
        assert "scope-selected" in metric.denominator_meaning
        if dimension in {
            AuthorizationScoredDimension.BINDING_STATUS,
            AuthorizationScoredDimension.LIFECYCLE_STATUS,
        }:
            assert "not_applicable" in metric.denominator_meaning
