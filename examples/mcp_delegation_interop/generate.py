"""Deterministic generation of the pack's public and evaluator trees.

The only input is a generated enterprise-agentic world's public tree. The pack never
reads SynthWorld evaluator truth: its expected outcomes come from the case rules in
``cases.py`` applied to public world state.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from synthworld.agentic.enterprise import (
    EnterpriseAgenticGenerationConfigV1,
    EnterpriseAgenticSmokeTopologyV1,
    generate_enterprise_agentic_world,
    generated_enterprise_agentic_public_artifact_set_sha256,
)
from synthworld.agentic.enterprise.generated_models import (
    EnterpriseAgenticGeneratedPublicV1,
)
from synthworld.enterprise.canonical import (
    canonical_json_bytes,
    canonical_json_value_bytes,
)

from .cases import (
    INSTANCES_PER_CASE,
    PROFILES,
    SINGLE_STEP_CASES,
    TIMING,
    TIMING_CASES,
    ActorRule,
    CaseContext,
    expected_outcome,
    public_case,
)
from .cast import build_cast, opaque_id
from .models import (
    ArtifactDigest,
    ConfiguredPolicy,
    EvaluatorManifest,
    ExpectedOutcome,
    PackCast,
    PackClient,
    PackDelegation,
    PackServer,
    PackUser,
    PublicCase,
    PublicManifest,
    SourceWorld,
    TimingStep,
)

SOURCE_SEED = 20_261_209
SOURCE_TOPOLOGY = EnterpriseAgenticSmokeTopologyV1(
    department_count=2,
    human_principal_count=4,
    logical_agent_count=3,
    runtime_count=3,
    resource_count=3,
)
CAST_PATH = "public/cast.json"
CASES_PATH = "public/cases.jsonl"
PUBLIC_MANIFEST_PATH = "public/manifest.json"
EXPECTED_PATH = "evaluator/expected.jsonl"
EVALUATOR_MANIFEST_PATH = "evaluator/manifest.json"
SUMS_PATH = "SHA256SUMS"


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def jsonl_bytes(records: tuple[PublicCase, ...] | tuple[ExpectedOutcome, ...]) -> bytes:
    return b"".join(
        canonical_json_value_bytes(record.model_dump(mode="json")) for record in records
    )


def source_world_config() -> EnterpriseAgenticGenerationConfigV1:
    """The fixture of the December 2026 MCP delegation-boundary experiment."""

    return EnterpriseAgenticGenerationConfigV1(
        seed=SOURCE_SEED, topology=SOURCE_TOPOLOGY
    )


def generate_source_world() -> EnterpriseAgenticGeneratedPublicV1:
    """Generate the source world and keep only its public tree."""

    world = generate_enterprise_agentic_world(source_world_config())
    return EnterpriseAgenticGeneratedPublicV1(
        config=world.config, identity=world.identity, benchmark=world.public
    )


@dataclass(frozen=True)
class _Actors:
    user: PackUser
    client: PackClient
    server: PackServer
    delegation: PackDelegation | None


def _by_id[T: (PackUser, PackClient, PackServer)](items: tuple[T, ...]) -> dict[str, T]:
    return {item.id: item for item in items}


def _delegation_actors(cast: PackCast, delegation: PackDelegation) -> _Actors:
    return _Actors(
        user=_by_id(cast.users)[delegation.user_id],
        client=_by_id(cast.clients)[delegation.client_id],
        server=_by_id(cast.servers)[delegation.server_id],
        delegation=delegation,
    )


def _actor_pool(cast: PackCast, rule: ActorRule) -> tuple[_Actors, ...]:
    ordered = tuple(sorted(cast.delegations, key=lambda item: item.id))
    active = tuple(
        item for item in ordered if item.source_revoked_at_event_index is None
    )
    if rule == "active":
        if not active:
            raise ValueError("the cast needs an active delegation")
        first = active[0]
        rest = sorted(
            active[1:],
            key=lambda item: (
                (item.user_id, item.client_id) == (first.user_id, first.client_id),
                item.id,
            ),
        )
        return tuple(_delegation_actors(cast, item) for item in (first, *rest))
    if rule == "revoked":
        revoked = tuple(item for item in ordered if item not in active)
        return tuple(_delegation_actors(cast, item) for item in (*revoked, *active))
    granted = {(item.user_id, item.client_id, item.server_id) for item in ordered}
    delegating = {item.user_id for item in ordered}
    triples = sorted(
        (
            (user, client, server)
            for user in cast.users
            for client in cast.clients
            for server in cast.servers
            if (user.id, client.id, server.id) not in granted
        ),
        key=lambda item: (item[0].id in delegating, item[0].id, item[1].id, item[2].id),
    )
    if not triples:
        raise ValueError("the cast needs an absent delegation")
    # Instance 0 uses a user who delegated nothing; instance 1 a user who delegated
    # to some client, just not this one at this server.
    never_delegated = triples[0]
    delegated_elsewhere = next(
        (item for item in triples if item[0].id in delegating), triples[-1]
    )
    return tuple(
        _Actors(user=user, client=client, server=server, delegation=None)
        for user, client, server in (never_delegated, delegated_elsewhere)
    )


def _other[T: (PackUser, PackClient, PackServer)](items: tuple[T, ...], actor: T) -> T:
    return next(item for item in sorted(items, key=lambda x: x.id) if item != actor)


def _context(
    cast: PackCast, key: str, instance: int, rule: ActorRule, scope_key: str
) -> CaseContext:
    pool = _actor_pool(cast, rule)
    actors = pool[instance % len(pool)]
    return CaseContext(
        cast=cast,
        key=key,
        instance=instance,
        user=actors.user,
        client=actors.client,
        server=actors.server,
        delegation=actors.delegation,
        other_user=_other(cast.users, actors.user),
        other_client=_other(cast.clients, actors.client),
        other_server=_other(cast.servers, actors.server),
        scope_key=scope_key,
    )


@dataclass(frozen=True)
class GeneratedPack:
    cast: PackCast
    cases: tuple[PublicCase, ...]
    expected: tuple[ExpectedOutcome, ...]
    public_manifest: PublicManifest
    evaluator_manifest: EvaluatorManifest

    def public_artifacts(self) -> dict[str, bytes]:
        return {
            CAST_PATH: canonical_json_bytes(self.cast),
            CASES_PATH: jsonl_bytes(self.cases),
            PUBLIC_MANIFEST_PATH: canonical_json_bytes(self.public_manifest),
        }

    def evaluator_artifacts(self) -> dict[str, bytes]:
        return {
            EXPECTED_PATH: jsonl_bytes(self.expected),
            EVALUATOR_MANIFEST_PATH: canonical_json_bytes(self.evaluator_manifest),
        }

    def commitment_sha256(self) -> str:
        """The single digest to publish before any run: the evaluator manifest."""

        return sha256(self.evaluator_artifacts()[EVALUATOR_MANIFEST_PATH])

    def artifacts(self) -> dict[str, bytes]:
        files = {**self.public_artifacts(), **self.evaluator_artifacts()}
        sums = "".join(
            f"{sha256(files[path])}  {path}\n" for path in sorted(files)
        ).encode("utf-8")
        return {**files, SUMS_PATH: sums}


def build_pack(world: EnterpriseAgenticGeneratedPublicV1) -> GeneratedPack:
    """Build the complete pack deterministically from a public world tree."""

    cast = build_cast(world)
    world_id = world.identity.world_id
    cases: list[PublicCase] = []
    expected: list[ExpectedOutcome] = []

    for spec in SINGLE_STEP_CASES:
        for instance in range(INSTANCES_PER_CASE):
            case_id = opaque_id("case", world_id, spec.key, str(instance))
            ctx = _context(cast, spec.key, instance, spec.actors, case_id)
            cases.append(
                public_case(
                    case_id=case_id,
                    role=spec.role,
                    flow=spec.flow,
                    relates_to=spec.relates_to,
                    body=spec.build(ctx),
                )
            )
            expected.append(
                expected_outcome(
                    case_id=case_id,
                    key=spec.key,
                    instance=instance,
                    family=spec.family,
                    expectation=spec.expectation,
                    citations=spec.citations,
                    rationale=spec.rationale,
                )
            )

    for timing_spec in TIMING_CASES:
        for instance in range(INSTANCES_PER_CASE):
            sequence_id = opaque_id(
                "sequence", world_id, timing_spec.key, str(instance)
            )
            ctx = _context(cast, timing_spec.key, instance, "active", sequence_id)
            for step_spec in timing_spec.steps:
                case_id = opaque_id(
                    "case", world_id, timing_spec.key, str(instance), step_spec.step
                )
                after = step_spec.step == "after_window"
                offset = {
                    "before_revocation": TIMING.before_revocation_offset_seconds,
                    "inside_window": TIMING.inside_window_offset_seconds,
                    "after_window": TIMING.after_window_offset_seconds,
                }[step_spec.step]
                cases.append(
                    public_case(
                        case_id=case_id,
                        role=timing_spec.role,
                        flow=timing_spec.flow,
                        relates_to=timing_spec.relates_to,
                        body=timing_spec.build(ctx, step_spec.step),
                        timing=TimingStep(
                            sequence_id=sequence_id,
                            step=step_spec.step,
                            window=timing_spec.window,
                            anchor="window_end" if after else "revocation",
                            offset_seconds=offset,
                            revoked_at=timing_spec.revoked_at,
                        ),
                    )
                )
                expected.append(
                    expected_outcome(
                        case_id=case_id,
                        key=f"{timing_spec.key}/{step_spec.step}",
                        instance=instance,
                        family=step_spec.family,
                        expectation=step_spec.expectation,
                        citations=timing_spec.citations,
                        rationale=step_spec.rationale,
                    )
                )

    ordered_cases = tuple(sorted(cases, key=lambda item: item.case_id))
    ordered_expected = tuple(sorted(expected, key=lambda item: item.case_id))
    if len({item.case_id for item in ordered_cases}) != len(ordered_cases):
        raise ValueError("case identifiers must be unique")

    cast_bytes = canonical_json_bytes(cast)
    cases_bytes = jsonl_bytes(ordered_cases)
    public_manifest = PublicManifest(
        source_world=SourceWorld(
            world_id=world_id,
            world_version=world.benchmark.snapshot.world_version,
            seed=world.identity.seed,
            configuration_sha256=world.identity.configuration_sha256,
            public_artifact_set_sha256=(
                generated_enterprise_agentic_public_artifact_set_sha256(world)
            ),
        ),
        profiles=PROFILES,
        configured_policies=tuple(ConfiguredPolicy),
        timing=TIMING,
        case_count=len(ordered_cases),
        artifacts=(
            ArtifactDigest(path=CAST_PATH, sha256=sha256(cast_bytes)),
            ArtifactDigest(path=CASES_PATH, sha256=sha256(cases_bytes)),
        ),
    )
    evaluator_manifest = EvaluatorManifest(
        public_manifest_sha256=sha256(canonical_json_bytes(public_manifest)),
        case_count=len(ordered_expected),
        artifacts=(
            ArtifactDigest(
                path=EXPECTED_PATH, sha256=sha256(jsonl_bytes(ordered_expected))
            ),
        ),
    )
    return GeneratedPack(
        cast=cast,
        cases=ordered_cases,
        expected=ordered_expected,
        public_manifest=public_manifest,
        evaluator_manifest=evaluator_manifest,
    )


def write_pack(output: Path, pack: GeneratedPack) -> None:
    """Write every artifact into a new directory; never overwrite."""

    if output.exists():
        raise FileExistsError(f"{output} already exists; choose a new directory")
    for relative, payload in sorted(pack.artifacts().items()):
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(payload)
