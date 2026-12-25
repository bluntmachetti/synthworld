"""Command line for the MCP delegation negative-case pack.

    uv run python -m examples.mcp_delegation_interop generate --output pack
    uv run python -m examples.mcp_delegation_interop baseline reference \
        --public pack/public --profile london-2027-03+id-jag-06 --output run.json
    uv run python -m examples.mcp_delegation_interop validate \
        --public pack/public --submission run.json
    uv run python -m examples.mcp_delegation_interop score \
        --public pack/public --evaluator pack/evaluator --submission run.json \
        --output report.json

``generate``, ``baseline`` and ``validate`` never read the evaluator tree.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from synthworld.agentic.enterprise import load_generated_enterprise_agentic_public_tree
from synthworld.enterprise.canonical import canonical_json_bytes

from .baselines import BASELINES, baseline_submission
from .generate import build_pack, generate_source_world, write_pack
from .scoring import (
    PackError,
    load_evaluator_tree,
    load_public_tree,
    parse_submission,
    score_submission,
    validate_submission,
)


def _write_new(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(payload)


def _generate(arguments: argparse.Namespace) -> int:
    world = (
        generate_source_world()
        if arguments.world_public is None
        else load_generated_enterprise_agentic_public_tree(arguments.world_public)
    )
    pack = build_pack(world)
    write_pack(arguments.output, pack)
    print(f"wrote {pack.public_manifest.case_count} cases to {arguments.output}")
    print(f"commitment (sha256 of evaluator/manifest.json): {pack.commitment_sha256()}")
    return 0


def _baseline(arguments: argparse.Namespace) -> int:
    public = load_public_tree(arguments.public)
    submission = baseline_submission(public, arguments.name, arguments.profile)
    _write_new(arguments.output, canonical_json_bytes(submission))
    return 0


def _validate(arguments: argparse.Namespace) -> int:
    public = load_public_tree(arguments.public)
    submission = parse_submission(arguments.submission.read_bytes())
    validate_submission(public, submission)
    print(f"valid: {len(submission.rows)} rows for profile {submission.profile_id}")
    return 0


def _score(arguments: argparse.Namespace) -> int:
    public = load_public_tree(arguments.public)
    evaluator = load_evaluator_tree(arguments.evaluator, public)
    payload = arguments.submission.read_bytes()
    report = score_submission(public, evaluator, parse_submission(payload), payload)
    _write_new(arguments.output, canonical_json_bytes(report))
    for item in report.metrics:
        labels = "/".join(
            value for value in (item.family, item.strength) if value is not None
        )
        value = "n/a" if item.metric.value is None else f"{item.metric.value:.3f}"
        print(
            f"{item.name}[{labels}]: {value} "
            f"({item.metric.numerator:g}/{item.metric.denominator:g})"
        )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m examples.mcp_delegation_interop")
    commands = parser.add_subparsers(dest="command", required=True)

    generate = commands.add_parser("generate", help="write a new pack directory")
    generate.add_argument("--output", type=Path, required=True)
    generate.add_argument(
        "--world-public",
        type=Path,
        help="a generated enterprise-agentic public tree to use instead of the "
        "default source world",
    )
    generate.set_defaults(handler=_generate)

    baseline = commands.add_parser("baseline", help="write a baseline submission")
    baseline.add_argument("name", choices=sorted(BASELINES))
    baseline.add_argument("--public", type=Path, required=True)
    baseline.add_argument("--profile", required=True)
    baseline.add_argument("--output", type=Path, required=True)
    baseline.set_defaults(handler=_baseline)

    validate = commands.add_parser("validate", help="check a submission, public only")
    validate.add_argument("--public", type=Path, required=True)
    validate.add_argument("--submission", type=Path, required=True)
    validate.set_defaults(handler=_validate)

    score = commands.add_parser("score", help="score a submission")
    score.add_argument("--public", type=Path, required=True)
    score.add_argument("--evaluator", type=Path, required=True)
    score.add_argument("--submission", type=Path, required=True)
    score.add_argument("--output", type=Path, required=True)
    score.set_defaults(handler=_score)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        result: int = arguments.handler(arguments)
    except (PackError, FileExistsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return result


if __name__ == "__main__":
    raise SystemExit(main())
