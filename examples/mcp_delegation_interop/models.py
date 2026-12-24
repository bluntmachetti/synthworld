"""Typed public, evaluator, submission, and report records for the pack.

Public records describe setup and stimulus only. Expected decisions, statuses, error
codes, strengths, families, and case keys exist only in the evaluator records, which
are separately typed and separately serialized.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final, Literal

from pydantic import Field, model_validator

from synthworld.models import DenominatedMetric, SyntheticModel

PACK_ID: Final = "mcp-delegation-interop"
PACK_VERSION: Final = "0.1.0"
SCHEMA_VERSION: Final = "0.1.0"


class RoleUnderTest(StrEnum):
    IDENTITY_PROVIDER = "identity_provider"
    AUTHORIZATION_SERVER = "authorization_server"
    MCP_SERVER = "mcp_server"
    GATEWAY = "gateway"


class Flow(StrEnum):
    EMA = "ema"
    CIMD = "cimd"
    OAUTH = "oauth"
    GATEWAY = "gateway"


class Decision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


class Strength(StrEnum):
    """Normative strength of one expected element."""

    POSITIVE = "positive"
    MUST = "must"
    SHOULD = "should"
    EVENT_RULE = "event_rule"
    CONFIGURED_POLICY = "configured_policy"
    PACK_POLICY = "pack_policy"
    UNSPECIFIED = "unspecified"


class Family(StrEnum):
    POSITIVE_CONTROL = "positive_control"
    DELEGATION_ABSENT = "delegation_absent"
    DELEGATION_REVOKED = "delegation_revoked"
    WORKLOAD_INVALID = "workload_invalid"
    BINDING_MISMATCH = "binding_mismatch"
    EXPIRED = "expired"
    TOKEN_TYPE = "token_type"  # noqa: S105 - vocabulary label, not a credential
    SCOPE = "scope"
    NO_TOKEN = "no_token"  # noqa: S105 - vocabulary label, not a credential
    PASSTHROUGH = "passthrough"
    REPLAY = "replay"


class ConfiguredPolicy(StrEnum):
    """Policies a submission must declare before configured-policy cases count."""

    IDP_ENFORCES_CAST_DELEGATIONS = "idp_enforces_cast_delegations"
    MCP_USER_SCOPED_TOOLS = "mcp_user_scoped_tools"
    MCP_RECORD_OWNER_BINDING = "mcp_record_owner_binding"


class Window(StrEnum):
    ID_JAG_LIFETIME = "id_jag_lifetime"
    ACCESS_TOKEN_LIFETIME = "access_token_lifetime"  # noqa: S105 - vocabulary label, not a credential
    INTROSPECTION_CACHE_TTL = "introspection_cache_ttl"


class TokenValidationMode(StrEnum):
    SELF_CONTAINED_JWT = "self_contained_jwt"
    INTROSPECTION = "introspection"


class RevocationPoint(StrEnum):
    IDENTITY_PROVIDER = "identity_provider"
    AUTHORIZATION_SERVER = "authorization_server"


class CredentialKind(StrEnum):
    REFRESH_TOKEN = "refresh_token"  # noqa: S105 - vocabulary label, not a credential
    ID_TOKEN = "id_token"  # noqa: S105 - vocabulary label, not a credential
    ID_JAG = "id_jag"
    JWT_SVID = "jwt_svid"
    X509_SVID = "x509_svid"
    ACCESS_TOKEN = "access_token"  # noqa: S105 - vocabulary label, not a credential


class RequestKind(StrEnum):
    TOKEN_EXCHANGE = "token_exchange"  # noqa: S105 - vocabulary label, not a credential
    JWT_BEARER_GRANT = "jwt_bearer_grant"
    CLIENT_CREDENTIALS_GRANT = "client_credentials_grant"
    MCP_TOOL_CALL = "mcp_tool_call"
    GATEWAY_TOOL_CALL = "gateway_tool_call"


# Public cast ---------------------------------------------------------------------


class PackIssuer(SyntheticModel):
    label: str
    issuer: str


class PackUser(SyntheticModel):
    id: str
    display_name: str
    subject: str
    source_principal_id: str


class PackClient(SyntheticModel):
    """An MCP client workload with its own SPIFFE trust domain and CIMD URL."""

    id: str
    display_name: str
    client_id: str
    trust_domain: str
    spiffe_id: str
    cimd_spiffe_id: str
    spiffe_bundle_endpoint: str
    source_agent_id: str
    source_runtime_principal_id: str


class PackTool(SyntheticModel):
    name: str
    required_scope: str
    user_scoped: bool


class PackServer(SyntheticModel):
    id: str
    display_name: str
    resource_identifier: str
    tools: tuple[PackTool, ...] = Field(min_length=1)
    source_resource_id: str


class PackGateway(SyntheticModel):
    """An MCP gateway: a server toward clients and a client toward servers."""

    resource_identifier: str
    client_id: str


class PackDelegation(SyntheticModel):
    """One IdP policy grant: this client may act for this user at this server."""

    id: str
    user_id: str
    client_id: str
    server_id: str
    scopes: tuple[str, ...] = Field(min_length=1)
    source_delegation_id: str
    source_revoked_at_event_index: int | None = Field(default=None, ge=1)


class PackCast(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    foreign_trust_domain: str
    identity_provider: PackIssuer
    authorization_server: PackIssuer
    other_authorization_server: PackIssuer
    users: tuple[PackUser, ...] = Field(min_length=2)
    clients: tuple[PackClient, ...] = Field(min_length=2)
    servers: tuple[PackServer, ...] = Field(min_length=2)
    gateway: PackGateway
    delegations: tuple[PackDelegation, ...] = Field(min_length=1)


# Public cases --------------------------------------------------------------------


class CredentialTemplate(SyntheticModel):
    """What the tester mints in its own infrastructure; never credential bytes."""

    handle: str
    kind: CredentialKind
    issuer: str | None = None
    subject: str | None = None
    audience: tuple[str, ...] = ()
    client_id: str | None = None
    resource: str | None = None
    scopes: tuple[str, ...] = ()
    jose_typ: str | None = None
    signing_bundle_client_id: str | None = None
    trust_domain: str | None = None
    lifetime: Literal["unexpired", "expired"] = "unexpired"
    status_at_issuer: Literal["active", "revoked"] = "active"
    representation: Literal["jwt", "opaque"] | None = None
    granted_by: Literal["user_delegation", "client_credentials"] | None = None


class DelegationPrecondition(SyntheticModel):
    delegation_id: str | None
    user_id: str
    client_id: str
    server_id: str
    state: Literal["active", "revoked", "absent"]
    revoked_at: RevocationPoint | None = None


class ClientAuthentication(SyntheticModel):
    """How the client authenticates; describes setup, never the verdict."""

    methods: tuple[str, ...] = Field(min_length=1)
    credential_handle: str | None = None
    key_registration: Literal["registered", "unregistered"] = "registered"


class Stimulus(SyntheticModel):
    request: RequestKind
    target: str
    client_id: str
    client_authentication: ClientAuthentication | None = None
    subject_token_handle: str | None = None
    audience: str | None = None
    resource: str | None = None
    scopes: tuple[str, ...] = ()
    assertion_handle: str | None = None
    access_token_handle: str | None = None
    downstream_server_id: str | None = None
    tool: str | None = None
    record_owner_user_id: str | None = None
    repeat: int = Field(default=1, ge=1, le=2)


class TimingStep(SyntheticModel):
    sequence_id: str
    step: Literal["before_revocation", "inside_window", "after_window"]
    window: Window
    anchor: Literal["revocation", "window_end"]
    offset_seconds: int
    revoked_at: RevocationPoint


class PublicCase(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    case_id: str
    role_under_test: RoleUnderTest
    flow: Flow
    relates_to: tuple[str, ...] = Field(min_length=1)
    instructions: str
    delegation: DelegationPrecondition | None = None
    idp_session: Literal["active", "revoked"] | None = None
    token_validation: TokenValidationMode | None = None
    credentials: tuple[CredentialTemplate, ...] = ()
    stimulus: Stimulus
    timing: TimingStep | None = None


class SpecificationPin(SyntheticModel):
    specification: str
    revision: str
    url: str


class ErrorCodeProfile(SyntheticModel):
    id: str
    description: str
    pins: tuple[SpecificationPin, ...] = Field(min_length=1)


class SourceWorld(SyntheticModel):
    world_id: str
    world_version: str
    seed: int
    configuration_sha256: str
    public_artifact_set_sha256: str


class ArtifactDigest(SyntheticModel):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class TimingParameters(SyntheticModel):
    before_revocation_offset_seconds: int
    inside_window_offset_seconds: int
    after_window_offset_seconds: int


class PublicManifest(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    pack_id: Literal["mcp-delegation-interop"] = PACK_ID
    pack_version: Literal["0.1.0"] = PACK_VERSION
    oracle_free: Literal[True] = True
    source_world: SourceWorld
    profiles: tuple[ErrorCodeProfile, ...] = Field(min_length=1)
    configured_policies: tuple[ConfiguredPolicy, ...]
    timing: TimingParameters
    case_count: int = Field(ge=1)
    artifacts: tuple[ArtifactDigest, ...] = Field(min_length=1)


# Evaluator truth -----------------------------------------------------------------


class Citation(SyntheticModel):
    document: str
    section: str
    url: str


class ProfileCodes(SyntheticModel):
    profile_id: str
    accepted: tuple[str, ...] = Field(min_length=1)


class CheckExpectation(SyntheticModel):
    name: str
    expected: bool
    strength: Strength


class ExpectedOutcome(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    case_id: str
    case_key: str
    instance: int = Field(ge=0)
    family: Family
    decision: Decision | None
    decision_strength: Strength
    status: int | None = Field(default=None, ge=100, le=599)
    status_strength: Strength | None = None
    error_codes: tuple[ProfileCodes, ...] = ()
    error_code_strength: Strength | None = None
    error_code_conflict: bool = False
    checks: tuple[CheckExpectation, ...] = ()
    effect_count: int | None = Field(default=None, ge=0)
    configured_policy: ConfiguredPolicy | None = None
    citations: tuple[Citation, ...] = Field(min_length=1)
    rationale: str

    @model_validator(mode="after")
    def _validate_strengths(self) -> ExpectedOutcome:
        if self.decision is None and self.decision_strength is not Strength.UNSPECIFIED:
            raise ValueError("only unspecified expectations may omit a decision")
        if (self.status is None) != (self.status_strength is None):
            raise ValueError("an expected status needs exactly one strength")
        if bool(self.error_codes) != (self.error_code_strength is not None):
            raise ValueError("expected error codes need exactly one strength")
        if (self.decision_strength is Strength.CONFIGURED_POLICY) != (
            self.configured_policy is not None
        ):
            raise ValueError("configured-policy expectations must name the policy")
        return self


class EvaluatorManifest(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    pack_id: Literal["mcp-delegation-interop"] = PACK_ID
    pack_version: Literal["0.1.0"] = PACK_VERSION
    contains_expected_outcomes: Literal[True] = True
    public_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    case_count: int = Field(ge=1)
    artifacts: tuple[ArtifactDigest, ...] = Field(min_length=1)


# Submission ----------------------------------------------------------------------


class DeclaredWindows(SyntheticModel):
    id_jag_lifetime_seconds: int | None = Field(default=None, ge=1)
    access_token_lifetime_seconds: int | None = Field(default=None, ge=1)
    introspection_cache_ttl_seconds: int | None = Field(default=None, ge=0)


class CheckObservation(SyntheticModel):
    name: str
    value: bool


class ObservationRow(SyntheticModel):
    case_id: str
    status: Literal["executed", "not_executed", "unsupported"]
    reason: str | None = None
    decision: Decision | None = None
    http_status: int | None = Field(default=None, ge=100, le=599)
    error_code: str | None = None
    effect_count: int | None = Field(default=None, ge=0)
    checks: tuple[CheckObservation, ...] = ()
    token_validation: TokenValidationMode | None = None
    evidence_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _validate_status(self) -> ObservationRow:
        observed = (
            self.decision is not None
            or self.http_status is not None
            or self.error_code is not None
            or self.effect_count is not None
            or bool(self.checks)
        )
        if self.status == "executed":
            if self.decision is None:
                raise ValueError("an executed row must report its decision")
            if self.reason is not None:
                raise ValueError("an executed row cannot carry a skip reason")
        else:
            if self.reason is None or not self.reason.strip():
                raise ValueError("a row that was not executed must explain why")
            if observed:
                raise ValueError("a row that was not executed cannot report results")
        names = [item.name for item in self.checks]
        if len(names) != len(set(names)):
            raise ValueError("check names must be unique within a row")
        return self


class Submission(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    pack_id: Literal["mcp-delegation-interop"] = PACK_ID
    pack_version: Literal["0.1.0"] = PACK_VERSION
    profile_id: str
    implementation_label: str | None = None
    declared_policies: tuple[ConfiguredPolicy, ...] = ()
    declared_windows: DeclaredWindows = DeclaredWindows()
    rows: tuple[ObservationRow, ...]


# Report --------------------------------------------------------------------------


class PackMetric(SyntheticModel):
    name: str
    family: Family | None = None
    strength: Strength | None = None
    metric: DenominatedMetric


class ObservationSummary(SyntheticModel):
    case_key: str
    family: Family
    step: str | None
    executed: int = Field(ge=0)
    allowed: int = Field(ge=0)
    denied: int = Field(ge=0)


class CoverageSummary(SyntheticModel):
    family: Family
    expected_instances: int = Field(ge=0)
    executed: int = Field(ge=0)
    not_executed: int = Field(ge=0)
    unsupported: int = Field(ge=0)
    not_submitted: int = Field(ge=0)
    policy_not_declared: int = Field(ge=0)
    effect_unassessed: int = Field(ge=0)
    response_unassessed: int = Field(ge=0)


class PackReport(SyntheticModel):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    pack_id: Literal["mcp-delegation-interop"] = PACK_ID
    pack_version: Literal["0.1.0"] = PACK_VERSION
    profile_id: str
    submission_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    public_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluator_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    declared_policies: tuple[ConfiguredPolicy, ...]
    declared_windows: DeclaredWindows
    metrics: tuple[PackMetric, ...]
    observations: tuple[ObservationSummary, ...]
    coverage: tuple[CoverageSummary, ...]
