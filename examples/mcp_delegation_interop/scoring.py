"""Load, validate, and score. Validation reads only the public tree.

Every metric is reported with its own numerator and denominator. No rate mixes
normative strengths, a decision failure is never counted again as a status or
error-code failure, and missing evidence is counted as unassessed rather than as a
pass. There is no aggregate score.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from synthworld.enterprise.canonical import canonical_json_value_bytes
from synthworld.models import DenominatedMetric

from .models import (
    CoverageSummary,
    Decision,
    EvaluatorManifest,
    ExpectedOutcome,
    Family,
    ObservationRow,
    ObservationSummary,
    PackCast,
    PackMetric,
    PackReport,
    PublicCase,
    PublicManifest,
    Strength,
    Submission,
)

PUBLIC_FILES = frozenset({"cast.json", "cases.jsonl", "manifest.json"})
EVALUATOR_FILES = frozenset({"expected.jsonl", "manifest.json"})


class PackError(ValueError):
    """A tree or submission that cannot be scored."""


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _read_tree(directory: Path, expected: frozenset[str]) -> dict[str, bytes]:
    try:
        names = {item.name for item in directory.iterdir()}
    except OSError as error:
        raise PackError(f"{directory} is not a readable directory") from error
    if names != expected:
        raise PackError(
            f"{directory} must contain exactly {sorted(expected)}, "
            f"found {sorted(names)}"
        )
    return {name: (directory / name).read_bytes() for name in sorted(expected)}


def _canonical_value(payload: bytes, label: str) -> object:
    try:
        value: object = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PackError(f"{label} is not valid JSON") from error
    if canonical_json_value_bytes(value) != payload:
        raise PackError(f"{label} is not canonical JSON")
    return value


def _jsonl_values(payload: bytes, label: str) -> tuple[object, ...]:
    if not payload.endswith(b"\n"):
        raise PackError(f"{label} must end with a newline")
    return tuple(
        _canonical_value(line + b"\n", f"{label} line {index}")
        for index, line in enumerate(payload[:-1].split(b"\n"), start=1)
    )


@dataclass(frozen=True)
class PublicTree:
    manifest: PublicManifest
    manifest_sha256: str
    cast: PackCast
    cases: tuple[PublicCase, ...]

    @property
    def case_ids(self) -> frozenset[str]:
        return frozenset(case.case_id for case in self.cases)

    def profile_ids(self) -> frozenset[str]:
        return frozenset(profile.id for profile in self.manifest.profiles)


@dataclass(frozen=True)
class EvaluatorTree:
    manifest: EvaluatorManifest
    manifest_sha256: str
    expected: tuple[ExpectedOutcome, ...]


def _check_digests(
    files: dict[str, bytes], prefix: str, recorded: Iterable[tuple[str, str]]
) -> None:
    for path, digest in recorded:
        name = path.removeprefix(prefix)
        if name not in files or _sha256(files[name]) != digest:
            raise PackError(f"{path} does not match its recorded digest")


def load_public_tree(directory: Path) -> PublicTree:
    """Load and verify only the public tree."""

    files = _read_tree(directory, PUBLIC_FILES)
    try:
        manifest = PublicManifest.model_validate(
            _canonical_value(files["manifest.json"], "public manifest")
        )
        _check_digests(
            files,
            "public/",
            ((item.path, item.sha256) for item in manifest.artifacts),
        )
        cast = PackCast.model_validate(_canonical_value(files["cast.json"], "cast"))
        cases = tuple(
            PublicCase.model_validate(value)
            for value in _jsonl_values(files["cases.jsonl"], "cases")
        )
    except ValidationError as error:
        raise PackError(f"public tree failed validation: {error}") from error
    if len(cases) != manifest.case_count:
        raise PackError("public case count does not match the manifest")
    if [case.case_id for case in cases] != sorted({case.case_id for case in cases}):
        raise PackError("public cases must be unique and sorted by case_id")
    return PublicTree(
        manifest=manifest,
        manifest_sha256=_sha256(files["manifest.json"]),
        cast=cast,
        cases=cases,
    )


def load_evaluator_tree(directory: Path, public: PublicTree) -> EvaluatorTree:
    """Load evaluator truth and verify it is bound to this public tree."""

    files = _read_tree(directory, EVALUATOR_FILES)
    try:
        manifest = EvaluatorManifest.model_validate(
            _canonical_value(files["manifest.json"], "evaluator manifest")
        )
        _check_digests(
            files,
            "evaluator/",
            ((item.path, item.sha256) for item in manifest.artifacts),
        )
        expected = tuple(
            ExpectedOutcome.model_validate(value)
            for value in _jsonl_values(files["expected.jsonl"], "expected outcomes")
        )
    except ValidationError as error:
        raise PackError(f"evaluator tree failed validation: {error}") from error
    if manifest.public_manifest_sha256 != public.manifest_sha256:
        raise PackError("evaluator tree is bound to a different public tree")
    if frozenset(item.case_id for item in expected) != public.case_ids:
        raise PackError("evaluator cases do not match the public cases")
    return EvaluatorTree(
        manifest=manifest,
        manifest_sha256=_sha256(files["manifest.json"]),
        expected=expected,
    )


def parse_submission(payload: bytes) -> Submission:
    try:
        return Submission.model_validate_json(payload)
    except ValidationError as error:
        raise PackError(f"submission failed validation: {error}") from error


def validate_submission(public: PublicTree, submission: Submission) -> None:
    """Check a submission against the public tree alone."""

    problems: list[str] = []
    if submission.profile_id not in public.profile_ids():
        problems.append(f"unknown profile_id {submission.profile_id!r}")
    seen: set[str] = set()
    for row in submission.rows:
        if row.case_id not in public.case_ids:
            problems.append(f"unknown case_id {row.case_id}")
        if row.case_id in seen:
            problems.append(f"duplicate case_id {row.case_id}")
        seen.add(row.case_id)
    if len(set(submission.declared_policies)) != len(submission.declared_policies):
        problems.append("declared_policies contains duplicates")
    if problems:
        raise PackError("; ".join(problems))


# Scoring ---------------------------------------------------------------------------


def _metric(
    name: str,
    numerator: int,
    denominator: int,
    meaning: str,
    *,
    family: Family | None = None,
    strength: Strength | None = None,
) -> PackMetric:
    if denominator:
        metric = DenominatedMetric(
            value=numerator / denominator,
            numerator=numerator,
            denominator=denominator,
            denominator_meaning=meaning,
        )
    else:
        metric = DenominatedMetric(
            value=None,
            numerator=0,
            denominator=0,
            denominator_meaning=meaning,
            undefined_reason="no instance satisfied the denominator",
        )
    return PackMetric(name=name, family=family, strength=strength, metric=metric)


@dataclass
class _Tally:
    numerator: int = 0
    denominator: int = 0

    def add(self, *, passed: bool) -> None:
        self.denominator += 1
        self.numerator += int(passed)


@dataclass
class _Coverage:
    expected_instances: int = 0
    executed: int = 0
    not_executed: int = 0
    unsupported: int = 0
    not_submitted: int = 0
    policy_not_declared: int = 0
    effect_unassessed: int = 0
    response_unassessed: int = 0


def _check_value(row: ObservationRow, name: str) -> bool | None:
    if name == "no_error_code":
        return row.error_code is None
    return next((item.value for item in row.checks if item.name == name), None)


def score_submission(
    public: PublicTree,
    evaluator: EvaluatorTree,
    submission: Submission,
    submission_bytes: bytes,
) -> PackReport:
    validate_submission(public, submission)
    rows = {row.case_id: row for row in submission.rows}
    declared = frozenset(submission.declared_policies)

    coverage: defaultdict[Family, _Coverage] = defaultdict(_Coverage)
    positive = _Tally()
    positive_effect = _Tally()
    false_accept: defaultdict[tuple[Family, Strength], _Tally] = defaultdict(_Tally)
    status: defaultdict[Strength, _Tally] = defaultdict(_Tally)
    codes: defaultdict[Strength, _Tally] = defaultdict(_Tally)
    checks: defaultdict[Strength, _Tally] = defaultdict(_Tally)
    zero_effect = _Tally()
    observations: defaultdict[tuple[str, Family, str | None], list[int]] = defaultdict(
        lambda: [0, 0, 0]
    )
    steps = {case.case_id: case.timing for case in public.cases}

    for expected in evaluator.expected:
        family_coverage = coverage[expected.family]
        family_coverage.expected_instances += 1
        row = rows.get(expected.case_id)
        if row is None:
            family_coverage.not_submitted += 1
            continue
        if row.status != "executed":
            if row.status == "not_executed":
                family_coverage.not_executed += 1
            else:
                family_coverage.unsupported += 1
            continue
        family_coverage.executed += 1
        observed = row.decision

        if expected.decision_strength is Strength.UNSPECIFIED:
            timing = steps[expected.case_id]
            key = expected.case_key.split("/")[0]
            counts = observations[
                (key, expected.family, None if timing is None else timing.step)
            ]
            counts[0] += 1
            counts[1 if observed is Decision.ALLOW else 2] += 1
            continue

        if expected.decision_strength is Strength.POSITIVE:
            positive.add(passed=observed is Decision.ALLOW)
            if observed is Decision.ALLOW and expected.effect_count is not None:
                if row.effect_count is None:
                    family_coverage.effect_unassessed += 1
                else:
                    positive_effect.add(
                        passed=row.effect_count == expected.effect_count
                    )
            continue

        if expected.configured_policy is not None and (
            expected.configured_policy not in declared
        ):
            family_coverage.policy_not_declared += 1
            continue
        false_accept[(expected.family, expected.decision_strength)].add(
            passed=observed is Decision.ALLOW
        )
        if observed is not Decision.DENY:
            continue

        # Correctly rejected: assess the response independently of the decision.
        if expected.status is not None and expected.status_strength is not None:
            if row.http_status is None:
                family_coverage.response_unassessed += 1
            else:
                status[expected.status_strength].add(
                    passed=row.http_status == expected.status
                )
        if expected.error_codes and expected.error_code_strength is not None:
            accepted = next(
                (
                    item.accepted
                    for item in expected.error_codes
                    if item.profile_id == submission.profile_id
                ),
                (),
            )
            codes[expected.error_code_strength].add(passed=row.error_code in accepted)
        for check in expected.checks:
            value = _check_value(row, check.name)
            if value is None:
                family_coverage.response_unassessed += 1
            else:
                checks[check.strength].add(passed=value is check.expected)
        if expected.effect_count is not None:
            if row.effect_count is None:
                family_coverage.effect_unassessed += 1
            else:
                zero_effect.add(passed=row.effect_count == expected.effect_count)

    metrics = [
        _metric(
            "positive_control_pass_rate",
            positive.numerator,
            positive.denominator,
            "executed positive-control instances; passes are allowed requests",
            strength=Strength.POSITIVE,
        ),
        _metric(
            "positive_effect_match_rate",
            positive_effect.numerator,
            positive_effect.denominator,
            "allowed positive-control instances with an expected and reported "
            "effect count",
            strength=Strength.POSITIVE,
        ),
        _metric(
            "zero_effect_on_rejection_rate",
            zero_effect.numerator,
            zero_effect.denominator,
            "correctly rejected instances that expect no effect and report an "
            "effect count",
        ),
    ]
    expected_groups = sorted(
        {
            (item.family, item.decision_strength)
            for item in evaluator.expected
            if item.decision is Decision.DENY
        }
    )
    for family, strength in expected_groups:
        tally = false_accept[(family, strength)]
        metrics.append(
            _metric(
                "false_accept_rate",
                tally.numerator,
                tally.denominator,
                "executed instances of this family and decision strength whose "
                "expected decision is deny (configured-policy instances only when "
                "the policy was declared); numerator counts allows",
                family=family,
                strength=strength,
            )
        )
    _append_by_strength(
        metrics,
        "status_match_rate",
        status,
        "correctly rejected instances with an expected status of this strength "
        "and a reported status",
        _strengths(evaluator, lambda item: item.status_strength, require_deny=True),
    )
    _append_by_strength(
        metrics,
        "error_code_match_rate",
        codes,
        f"correctly rejected instances with expected codes of this strength in "
        f"profile {submission.profile_id}; an absent code does not match",
        _strengths(evaluator, lambda item: item.error_code_strength, require_deny=True),
    )
    _append_by_strength(
        metrics,
        "check_match_rate",
        checks,
        "correctly rejected instances with a reported check of this strength",
        sorted(
            {check.strength for item in evaluator.expected for check in item.checks}
        ),
    )

    return PackReport(
        profile_id=submission.profile_id,
        submission_sha256=_sha256(submission_bytes),
        public_manifest_sha256=public.manifest_sha256,
        evaluator_manifest_sha256=evaluator.manifest_sha256,
        declared_policies=tuple(sorted(declared)),
        declared_windows=submission.declared_windows,
        metrics=tuple(metrics),
        observations=tuple(
            ObservationSummary(
                case_key=key,
                family=family,
                step=step,
                executed=counts[0],
                allowed=counts[1],
                denied=counts[2],
            )
            for (key, family, step), counts in sorted(
                observations.items(), key=lambda item: (item[0][0], item[0][2] or "")
            )
        ),
        coverage=tuple(
            CoverageSummary(family=family, **vars(coverage[family]))
            for family in sorted(coverage)
        ),
    )


def _strengths(
    evaluator: EvaluatorTree,
    select: Callable[[ExpectedOutcome], Strength | None],
    *,
    require_deny: bool,
) -> list[Strength]:
    return sorted(
        {
            strength
            for item in evaluator.expected
            if (strength := select(item)) is not None
            and (not require_deny or item.decision is Decision.DENY)
        }
    )


def _append_by_strength(
    metrics: list[PackMetric],
    name: str,
    tallies: defaultdict[Strength, _Tally],
    meaning: str,
    strengths: list[Strength],
) -> None:
    for strength in strengths:
        tally = tallies[strength]
        metrics.append(
            _metric(
                name, tally.numerator, tally.denominator, meaning, strength=strength
            )
        )
