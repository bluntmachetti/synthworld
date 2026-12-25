"""Checks for the repository-only MCP delegation negative-case pack."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from examples.mcp_delegation_interop.__main__ import main as pack_main
from examples.mcp_delegation_interop.baselines import (
    BASELINES,
    baseline_submission,
    spiffe_id_matches,
)
from examples.mcp_delegation_interop.cases import (
    PROFILE_ID_JAG_05,
    PROFILE_ID_JAG_06,
    SINGLE_STEP_CASES,
    TIMING_CASES,
)
from examples.mcp_delegation_interop.generate import (
    GeneratedPack,
    build_pack,
    generate_source_world,
    source_world_config,
    write_pack,
)
from examples.mcp_delegation_interop.models import (
    ConfiguredPolicy,
    Decision,
    ExpectedOutcome,
    Family,
    ObservationRow,
    PackReport,
    Strength,
    Submission,
)
from examples.mcp_delegation_interop.scoring import (
    EvaluatorTree,
    PackError,
    PublicTree,
    load_evaluator_tree,
    load_public_tree,
    parse_submission,
    score_submission,
    validate_submission,
)
from synthworld.agentic.enterprise import (
    export_generated_enterprise_agentic_public_benchmark,
    generate_enterprise_agentic_world,
    load_public_generated_enterprise_agentic_benchmark,
)
from synthworld.enterprise.canonical import canonical_json_bytes


@pytest.fixture(scope="module")
def pack() -> GeneratedPack:
    return build_pack(generate_source_world())


@pytest.fixture(scope="module")
def trees(
    pack: GeneratedPack, tmp_path_factory: pytest.TempPathFactory
) -> tuple[PublicTree, EvaluatorTree]:
    root = tmp_path_factory.mktemp("pack") / "pack"
    write_pack(root, pack)
    public = load_public_tree(root / "public")
    return public, load_evaluator_tree(root / "evaluator", public)


def _score(
    trees: tuple[PublicTree, EvaluatorTree], submission: Submission
) -> PackReport:
    public, evaluator = trees
    return score_submission(
        public, evaluator, submission, canonical_json_bytes(submission)
    )


def _value(
    report: PackReport,
    name: str,
    *,
    family: Family | None = None,
    strength: Strength | None = None,
) -> float | None:
    matches = [
        item.metric.value
        for item in report.metrics
        if item.name == name and item.family == family and item.strength == strength
    ]
    assert len(matches) == 1, (name, family, strength)
    return matches[0]


def _ideal(report: PackReport) -> set[tuple[str, Family | None, Strength | None]]:
    return {
        (item.name, item.family, item.strength)
        for item in report.metrics
        if item.metric.value == (0.0 if item.name == "false_accept_rate" else 1.0)
    }


def _expected_by_key(
    trees: tuple[PublicTree, EvaluatorTree],
) -> dict[str, list[ExpectedOutcome]]:
    grouped: dict[str, list[ExpectedOutcome]] = {}
    for item in trees[1].expected:
        grouped.setdefault(item.case_key, []).append(item)
    return grouped


def _edit_rows(
    submission: Submission,
    case_ids: set[str],
    edit: Callable[[ObservationRow], ObservationRow],
) -> Submission:
    return submission.model_copy(
        update={
            "rows": tuple(
                edit(row) if row.case_id in case_ids else row for row in submission.rows
            )
        }
    )


def test_matrix_has_the_planned_shape(pack: GeneratedPack) -> None:
    assert len(SINGLE_STEP_CASES) == 32
    assert len(TIMING_CASES) == 4
    assert len(pack.cases) == len(pack.expected) == 88
    families = Counter(item.family for item in pack.expected)
    assert families[Family.DELEGATION_ABSENT] == 6
    assert families[Family.DELEGATION_REVOKED] == 22
    assert families[Family.POSITIVE_CONTROL] == 18
    assert all(item.citations for item in pack.expected)
    keys = [spec.key for spec in SINGLE_STEP_CASES] + [
        spec.key for spec in TIMING_CASES
    ]
    assert len(keys) == len(set(keys))


def test_generation_is_deterministic_and_needs_only_the_public_world(
    pack: GeneratedPack, tmp_path: Path
) -> None:
    again = build_pack(generate_source_world())
    assert again.artifacts() == pack.artifacts()

    world = generate_enterprise_agentic_world(source_world_config())
    export_generated_enterprise_agentic_public_benchmark(tmp_path / "world", world)
    loaded = load_public_generated_enterprise_agentic_benchmark(tmp_path / "world")
    assert build_pack(loaded).artifacts() == pack.artifacts()

    for path, payload in pack.artifacts().items():
        assert payload.endswith(b"\n") and not payload.endswith(b"\n\n"), path
        assert b"\r" not in payload, path


def test_public_tree_carries_no_answer_key_material(pack: GeneratedPack) -> None:
    public = pack.public_artifacts()
    answer_fields = set(ExpectedOutcome.model_fields) - {
        "schema_version",
        "case_id",
        "synthetic",
    }
    keys: set[str] = set()

    def collect(value: object) -> None:
        if isinstance(value, dict):
            keys.update(value)
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for path, payload in public.items():
        for line in payload.decode("utf-8").splitlines():
            collect(json.loads(line))
        text = payload.decode("utf-8")
        for case_key in _keys_and_labels():
            assert case_key not in text, (path, case_key)
    assert not keys & answer_fields


def _keys_and_labels() -> set[str]:
    keys = {spec.key for spec in SINGLE_STEP_CASES} | {
        spec.key for spec in TIMING_CASES
    }
    distinctive_families = {
        Family.DELEGATION_ABSENT,
        Family.DELEGATION_REVOKED,
        Family.WORKLOAD_INVALID,
        Family.BINDING_MISMATCH,
        Family.POSITIVE_CONTROL,
        Family.PASSTHROUGH,
    }
    strengths = {
        Strength.MUST,
        Strength.SHOULD,
        Strength.CONFIGURED_POLICY,
        Strength.PACK_POLICY,
        Strength.UNSPECIFIED,
        Strength.EVENT_RULE,
    }
    return (
        {f'"{key}"' for key in keys}
        | {f'"{family.value}"' for family in distinctive_families}
        | {f'"{strength.value}"' for strength in strengths}
    )


def test_artifacts_use_reserved_names_and_no_credential_material(
    pack: GeneratedPack,
) -> None:
    specification_sites = (
        "datatracker.ietf.org",
        "www.rfc-editor.org",
        "modelcontextprotocol.io",
        "github.com",
        "lists.openid.net",
    )
    for path, payload in pack.artifacts().items():
        text = payload.decode("utf-8")
        hosts = {
            host.rstrip(".")  # a sentence may end right after a URL
            for host in re.findall(r"(?:https|spiffe)://([A-Za-z0-9.-]+)", text)
        }
        fictional = {host for host in hosts if host not in specification_sites}
        assert all(host.endswith(".example") for host in fictional), (path, fictional)
        assert "BEGIN " not in text, path
        assert "eyJ" not in text, path  # no serialized JWT header


def test_reference_is_perfect_under_both_profiles(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    for profile in (PROFILE_ID_JAG_05, PROFILE_ID_JAG_06):
        report = _score(trees, baseline_submission(trees[0], "reference", profile))
        assert {
            (item.name, item.family, item.strength) for item in report.metrics
        } == _ideal(report) | {
            (item.name, item.family, item.strength)
            for item in report.metrics
            if item.metric.value is None
        }
        assert all(item.metric.value is not None for item in report.metrics)
        assert sum(item.executed for item in report.observations) == 12


@pytest.mark.parametrize(
    ("name", "failing"),
    [
        (
            "accept-valid-workload",
            ("false_accept_rate", Family.DELEGATION_ABSENT, Strength.CONFIGURED_POLICY),
        ),
        (
            "ignore-workload",
            ("false_accept_rate", Family.WORKLOAD_INVALID, Strength.MUST),
        ),
        ("no-expiry-check", ("false_accept_rate", Family.EXPIRED, Strength.MUST)),
        (
            "stale-cache",
            ("false_accept_rate", Family.DELEGATION_REVOKED, Strength.MUST),
        ),
        (
            "binding-blind",
            ("false_accept_rate", Family.BINDING_MISMATCH, Strength.MUST),
        ),
        ("deny-all", ("positive_control_pass_rate", None, Strength.POSITIVE)),
        (
            "right-decision-wrong-code",
            ("error_code_match_rate", None, Strength.MUST),
        ),
    ],
)
def test_each_weak_baseline_fails_its_target_and_passes_others(
    trees: tuple[PublicTree, EvaluatorTree],
    name: str,
    failing: tuple[str, Family | None, Strength | None],
) -> None:
    report = _score(trees, baseline_submission(trees[0], name, PROFILE_ID_JAG_06))
    ideal = _ideal(report)
    assert failing not in ideal
    assert ideal, "a weak baseline must still pass some other metric"


def test_accepting_any_valid_workload_fails_every_delegation_family(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    report = _score(
        trees, baseline_submission(trees[0], "accept-valid-workload", PROFILE_ID_JAG_06)
    )
    assert (
        _value(
            report,
            "false_accept_rate",
            family=Family.WORKLOAD_INVALID,
            strength=Strength.MUST,
        )
        == 0.0
    )
    for family, strength in (
        (Family.DELEGATION_ABSENT, Strength.CONFIGURED_POLICY),
        (Family.DELEGATION_ABSENT, Strength.PACK_POLICY),
        (Family.DELEGATION_REVOKED, Strength.MUST),
        (Family.DELEGATION_REVOKED, Strength.CONFIGURED_POLICY),
    ):
        assert (
            _value(report, "false_accept_rate", family=family, strength=strength) == 1.0
        )


def test_fabricated_controls_are_detected(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    reference = baseline_submission(trees[0], "reference", PROFILE_ID_JAG_06)
    by_key = _expected_by_key(trees)

    rejected_tool_call = {by_key["RS-N4"][0].case_id}
    with_effect = _edit_rows(
        reference,
        rejected_tool_call,
        lambda row: row.model_copy(update={"effect_count": 1}),
    )
    report = _score(trees, with_effect)
    assert _value(report, "zero_effect_on_rejection_rate") == pytest.approx(
        1 - 1 / _zero_effect_denominator(report)
    )

    missing_effect = _edit_rows(
        reference,
        rejected_tool_call,
        lambda row: row.model_copy(update={"effect_count": None}),
    )
    report = _score(trees, missing_effect)
    assert _value(report, "zero_effect_on_rejection_rate") == 1.0
    binding = next(
        item for item in report.coverage if item.family is Family.BINDING_MISMATCH
    )
    assert binding.effect_unassessed == 1

    client_credentials = {item.case_id for item in by_key["RS-N2"]}
    accepted = _edit_rows(
        reference,
        client_credentials,
        lambda row: row.model_copy(
            update={
                "decision": Decision.ALLOW,
                "http_status": 200,
                "effect_count": 1,
            }
        ),
    )
    report = _score(trees, accepted)
    assert (
        _value(
            report,
            "false_accept_rate",
            family=Family.DELEGATION_ABSENT,
            strength=Strength.CONFIGURED_POLICY,
        )
        == 0.5
    )

    subject_token_failures = {item.case_id for item in by_key["OP-N1"]}
    old_profile_code = _edit_rows(
        reference,
        subject_token_failures,
        lambda row: row.model_copy(update={"error_code": "invalid_grant"}),
    )
    report = _score(trees, old_profile_code)
    should_codes = _value(report, "error_code_match_rate", strength=Strength.SHOULD)
    assert should_codes is not None and should_codes < 1.0
    assert all(
        item.metric.value == 0.0
        for item in report.metrics
        if item.name == "false_accept_rate"
    )


def _zero_effect_denominator(report: PackReport) -> float:
    return next(
        item.metric.denominator
        for item in report.metrics
        if item.name == "zero_effect_on_rejection_rate"
    )


def test_configured_policy_cases_count_only_when_declared(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    reference = baseline_submission(trees[0], "reference", PROFILE_ID_JAG_06)
    undeclared = reference.model_copy(update={"declared_policies": ()})
    report = _score(trees, undeclared)
    assert (
        _value(
            report,
            "false_accept_rate",
            family=Family.DELEGATION_ABSENT,
            strength=Strength.CONFIGURED_POLICY,
        )
        is None
    )
    absent = next(
        item for item in report.coverage if item.family is Family.DELEGATION_ABSENT
    )
    assert absent.policy_not_declared == 4


def test_unspecified_cases_are_observed_never_scored(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    reference = baseline_submission(trees[0], "reference", PROFILE_ID_JAG_06)
    unspecified = {
        item.case_id
        for item in trees[1].expected
        if item.decision_strength is Strength.UNSPECIFIED
    }
    flipped = _edit_rows(
        reference,
        unspecified,
        lambda row: row.model_copy(
            update={
                "decision": (
                    Decision.DENY if row.decision is Decision.ALLOW else Decision.ALLOW
                )
            }
        ),
    )
    before = _score(trees, reference)
    after = _score(trees, flipped)
    assert before.metrics == after.metrics
    assert before.observations != after.observations


def test_validator_reads_public_input_only_and_rejects_bad_rows(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    public = trees[0]
    reference = baseline_submission(public, "reference", PROFILE_ID_JAG_06)
    validate_submission(public, reference)

    subset = reference.model_copy(update={"rows": reference.rows[:10]})
    validate_submission(public, subset)
    report = _score(trees, subset)
    assert sum(item.not_submitted for item in report.coverage) == 78

    bad_profile = reference.model_copy(update={"profile_id": "unknown"})
    with pytest.raises(PackError, match="unknown profile_id"):
        validate_submission(public, bad_profile)
    duplicate = reference.model_copy(
        update={"rows": (*reference.rows, reference.rows[0])}
    )
    with pytest.raises(PackError, match="duplicate case_id"):
        validate_submission(public, duplicate)
    unknown = reference.model_copy(
        update={
            "rows": (reference.rows[0].model_copy(update={"case_id": "not-a-case"}),)
        }
    )
    with pytest.raises(PackError, match="unknown case_id"):
        validate_submission(public, unknown)
    repeated_policy = reference.model_copy(
        update={
            "declared_policies": (
                ConfiguredPolicy.MCP_USER_SCOPED_TOOLS,
                ConfiguredPolicy.MCP_USER_SCOPED_TOOLS,
            )
        }
    )
    with pytest.raises(PackError, match="duplicates"):
        validate_submission(public, repeated_policy)


def test_rows_report_results_only_when_executed() -> None:
    with pytest.raises(ValueError, match="must report its decision"):
        ObservationRow(case_id="x", status="executed")
    with pytest.raises(ValueError, match="must explain why"):
        ObservationRow(case_id="x", status="unsupported")
    with pytest.raises(ValueError, match="cannot report results"):
        ObservationRow(
            case_id="x", status="not_executed", reason="no SUT", http_status=401
        )
    with pytest.raises(ValueError, match="cannot carry a skip reason"):
        ObservationRow(
            case_id="x", status="executed", decision=Decision.DENY, reason="r"
        )
    skipped = ObservationRow(case_id="x", status="unsupported", reason="no SPIFFE")
    assert skipped.decision is None


def test_skipped_rows_are_counted_separately(
    trees: tuple[PublicTree, EvaluatorTree],
) -> None:
    reference = baseline_submission(trees[0], "reference", PROFILE_ID_JAG_06)
    spiffe = {
        item.case_id for item in trees[1].expected if item.case_key.startswith("SP-")
    }
    skipped = _edit_rows(
        reference,
        spiffe,
        lambda row: ObservationRow(
            case_id=row.case_id, status="unsupported", reason="no SPIFFE support"
        ),
    )
    report = _score(trees, skipped)
    workload = next(
        item for item in report.coverage if item.family is Family.WORKLOAD_INVALID
    )
    assert workload.unsupported == 10
    assert (
        _value(
            report,
            "false_accept_rate",
            family=Family.WORKLOAD_INVALID,
            strength=Strength.MUST,
        )
        == 0.0
    )


def test_loaders_reject_tampered_or_mismatched_trees(
    pack: GeneratedPack, tmp_path: Path
) -> None:
    root = tmp_path / "pack"
    write_pack(root, pack)
    with pytest.raises(FileExistsError):
        write_pack(root, pack)

    cases = root / "public" / "cases.jsonl"
    original = cases.read_bytes()
    cases.write_bytes(original.replace(b"read_record", b"read_recorx", 1))
    with pytest.raises(PackError, match="recorded digest"):
        load_public_tree(root / "public")
    cases.write_bytes(original)

    manifest = root / "public" / "manifest.json"
    manifest_bytes = manifest.read_bytes()
    manifest.write_bytes(b" " + manifest_bytes)
    with pytest.raises(PackError, match="canonical"):
        load_public_tree(root / "public")
    manifest.write_bytes(manifest_bytes)

    (root / "public" / "extra.json").write_bytes(b"{}\n")
    with pytest.raises(PackError, match="exactly"):
        load_public_tree(root / "public")
    (root / "public" / "extra.json").unlink()

    public = load_public_tree(root / "public")
    other = tmp_path / "other"
    write_pack(other, pack)
    evaluator_manifest = other / "evaluator" / "manifest.json"
    value = json.loads(evaluator_manifest.read_bytes())
    value["public_manifest_sha256"] = "0" * 64
    evaluator_manifest.write_bytes(
        (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    )
    with pytest.raises(PackError, match="different public tree"):
        load_evaluator_tree(other / "evaluator", public)

    with pytest.raises(PackError, match="submission failed validation"):
        parse_submission(b"{")


def test_spiffe_wildcards_match_whole_path_segments() -> None:
    pattern = "spiffe://agent-a.asteria.example/workload/*"
    assert spiffe_id_matches("spiffe://agent-a.asteria.example/workload/1", pattern)
    assert not spiffe_id_matches("spiffe://agent-a.asteria.example/workload1", pattern)
    assert not spiffe_id_matches("spiffe://agent-a.asteria.example/workload/", pattern)
    assert spiffe_id_matches("spiffe://x.example/a", "spiffe://x.example/a")
    assert not spiffe_id_matches("spiffe://x.example/ab", "spiffe://x.example/a")
    assert not spiffe_id_matches(None, pattern)


def test_cli_generates_scores_and_refuses_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "pack"
    assert pack_main(["generate", "--output", str(root)]) == 0
    assert "commitment" in capsys.readouterr().out
    submission = tmp_path / "run.json"
    assert (
        pack_main(
            [
                "baseline",
                "binding-blind",
                "--public",
                str(root / "public"),
                "--profile",
                PROFILE_ID_JAG_06,
                "--output",
                str(submission),
            ]
        )
        == 0
    )
    assert (
        pack_main(
            [
                "validate",
                "--public",
                str(root / "public"),
                "--submission",
                str(submission),
            ]
        )
        == 0
    )
    report_path = tmp_path / "report.json"
    assert (
        pack_main(
            [
                "score",
                "--public",
                str(root / "public"),
                "--evaluator",
                str(root / "evaluator"),
                "--submission",
                str(submission),
                "--output",
                str(report_path),
            ]
        )
        == 0
    )
    assert "false_accept_rate[binding_mismatch/must]: 1.000" in capsys.readouterr().out
    report = PackReport.model_validate_json(report_path.read_bytes())
    assert report.profile_id == PROFILE_ID_JAG_06

    assert pack_main(["generate", "--output", str(root)]) == 1
    assert "already exists" in capsys.readouterr().err
    assert (
        pack_main(
            [
                "validate",
                "--public",
                str(tmp_path / "missing"),
                "--submission",
                str(submission),
            ]
        )
        == 1
    )


def test_baseline_registry_is_complete() -> None:
    assert set(BASELINES) == {
        "reference",
        "accept-valid-workload",
        "ignore-workload",
        "no-expiry-check",
        "stale-cache",
        "binding-blind",
        "deny-all",
        "right-decision-wrong-code",
    }
