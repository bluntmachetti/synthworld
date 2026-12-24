"""The v0.1 case matrix: setup, stimulus, and expected outcome for every case.

Each case is single-factor: exactly one element of an otherwise valid request is
changed, so a system that skips the corresponding check fails that case and no
unrelated check can mask it. Every expected element carries a normative strength
and a citation. Behaviour the specifications leave open is an observation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from .cast import opaque_id, segment
from .models import (
    CheckExpectation,
    Citation,
    ClientAuthentication,
    ConfiguredPolicy,
    CredentialKind,
    CredentialTemplate,
    Decision,
    DelegationPrecondition,
    ErrorCodeProfile,
    ExpectedOutcome,
    Family,
    Flow,
    PackCast,
    PackClient,
    PackDelegation,
    PackServer,
    PackUser,
    ProfileCodes,
    PublicCase,
    RequestKind,
    RevocationPoint,
    RoleUnderTest,
    SpecificationPin,
    Stimulus,
    Strength,
    TimingParameters,
    TimingStep,
    TokenValidationMode,
    Window,
)

INSTANCES_PER_CASE = 2
PROFILE_ID_JAG_05 = "london-2027-03+id-jag-05"
PROFILE_ID_JAG_06 = "london-2027-03+id-jag-06"
TIMING = TimingParameters(
    before_revocation_offset_seconds=-10,
    inside_window_offset_seconds=10,
    after_window_offset_seconds=10,
)
ID_JAG_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:id-jag"  # noqa: S105 - URN
ID_JAG_TYP = "oauth-id-jag+jwt"
EMA_CLIENT_AUTH = ("spiffe_jwt", "spiffe_x509", "private_key_jwt")

_IETF = "https://datatracker.ietf.org/doc/html"
_RFC = "https://www.rfc-editor.org/rfc"
_MCP = "https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization"
_EMA = (
    "https://github.com/modelcontextprotocol/ext-auth/blob/main/specification/stable/"
    "enterprise-managed-authorization/2026-07-28/enterprise-managed-authorization.mdx"
)
_LONDON = (
    "https://lists.openid.net/pipermail/openid-aiim/attachments/20261215/"
    "42992569/attachment-0003.pdf"
)
_JAG05 = "draft-ietf-oauth-identity-assertion-authz-grant-05"
_JAG06 = "draft-ietf-oauth-identity-assertion-authz-grant-06"
_SPIFFE = "draft-ietf-oauth-spiffe-client-auth-03"


def _draft(name: str, section: str) -> Citation:
    return Citation(
        document=name, section=section, url=f"{_IETF}/{name}#section-{section}"
    )


def _rfc(number: int, section: str) -> Citation:
    return Citation(
        document=f"RFC {number}",
        section=section,
        url=f"{_RFC}/rfc{number}#section-{section}",
    )


def _mcp(section: str, page: str = "") -> Citation:
    return Citation(
        document="MCP 2026-07-28 authorization", section=section, url=f"{_MCP}{page}"
    )


def _london(section: str) -> Citation:
    return Citation(
        document="London MCP interop technical details v0.2",
        section=section,
        url=_LONDON,
    )


EMA_CITATION = Citation(
    document="MCP Enterprise-Managed Authorization 2026-07-28",
    section="5.1, 7.2",
    url=_EMA,
)

PROFILES = (
    ErrorCodeProfile(
        id=PROFILE_ID_JAG_05,
        description=(
            "London second MCP Security Interop pins with ID-JAG draft -05, as "
            "written in technical details v0.2 before the rules freeze."
        ),
        pins=(
            SpecificationPin(
                specification="MCP authorization",
                revision="2026-07-28 (London pin to be confirmed at freeze)",
                url=_MCP,
            ),
            SpecificationPin(
                specification="Identity Assertion JWT Authorization Grant",
                revision="-05",
                url=f"{_IETF}/{_JAG05}",
            ),
            SpecificationPin(
                specification="OAuth SPIFFE Client Authentication",
                revision="-03",
                url=f"{_IETF}/{_SPIFFE}",
            ),
            SpecificationPin(
                specification="OAuth Client ID Metadata Document",
                revision="-03",
                url=f"{_IETF}/draft-ietf-oauth-client-id-metadata-document-03",
            ),
        ),
    ),
    ErrorCodeProfile(
        id=PROFILE_ID_JAG_06,
        description=(
            "The same pins with ID-JAG draft -06, which changes the identity "
            "provider's error for a rejected subject token to invalid_request."
        ),
        pins=(
            SpecificationPin(
                specification="MCP authorization",
                revision="2026-07-28 (London pin to be confirmed at freeze)",
                url=_MCP,
            ),
            SpecificationPin(
                specification="Identity Assertion JWT Authorization Grant",
                revision="-06",
                url=f"{_IETF}/{_JAG06}",
            ),
            SpecificationPin(
                specification="OAuth SPIFFE Client Authentication",
                revision="-03",
                url=f"{_IETF}/{_SPIFFE}",
            ),
            SpecificationPin(
                specification="OAuth Client ID Metadata Document",
                revision="-03",
                url=f"{_IETF}/draft-ietf-oauth-client-id-metadata-document-03",
            ),
        ),
    ),
)
PROFILE_IDS = tuple(profile.id for profile in PROFILES)

# Error codes keyed by profile. Only the identity provider's code for a failed
# subject token differs between ID-JAG -05 and -06.
_SUBJECT_TOKEN_CODES: Mapping[str, tuple[str, ...]] = {
    PROFILE_ID_JAG_05: ("invalid_grant",),
    PROFILE_ID_JAG_06: ("invalid_request",),
}
_POLICY_REFUSAL_CODES = ("access_denied", "invalid_request")


def _same_codes(*codes: str) -> Mapping[str, tuple[str, ...]]:
    return dict.fromkeys(PROFILE_IDS, codes)


# Expectations --------------------------------------------------------------------


@dataclass(frozen=True)
class Expectation:
    decision: Decision | None
    decision_strength: Strength
    status: int | None = None
    status_strength: Strength | None = None
    codes: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    code_strength: Strength | None = None
    code_conflict: bool = False
    checks: tuple[tuple[str, bool, Strength], ...] = ()
    effect_count: int | None = None
    configured_policy: ConfiguredPolicy | None = None


def _allow(status: int = 200, effect_count: int | None = None) -> Expectation:
    return Expectation(
        decision=Decision.ALLOW,
        decision_strength=Strength.POSITIVE,
        status=status,
        status_strength=Strength.POSITIVE,
        effect_count=effect_count,
    )


def _observe() -> Expectation:
    return Expectation(decision=None, decision_strength=Strength.UNSPECIFIED)


def _token_endpoint_deny(
    codes: Mapping[str, tuple[str, ...]],
    *,
    decision_strength: Strength = Strength.MUST,
    code_strength: Strength = Strength.MUST,
    code_conflict: bool = False,
    configured_policy: ConfiguredPolicy | None = None,
) -> Expectation:
    return Expectation(
        decision=Decision.DENY,
        decision_strength=decision_strength,
        status=400,
        status_strength=Strength.MUST,
        codes=codes,
        code_strength=code_strength,
        code_conflict=code_conflict,
        configured_policy=configured_policy,
    )


def _client_auth_deny() -> Expectation:
    # RFC 6749 section 5.2 allows 400 or 401 for invalid_client, so the status is
    # not scored; the decision and the error code are.
    return Expectation(
        decision=Decision.DENY,
        decision_strength=Strength.MUST,
        codes=_same_codes("invalid_client"),
        code_strength=Strength.MUST,
    )


def _resource_deny(
    status: int,
    code: str | None,
    *,
    decision_strength: Strength = Strength.MUST,
    configured_policy: ConfiguredPolicy | None = None,
    checks: tuple[tuple[str, bool, Strength], ...] = (),
) -> Expectation:
    return Expectation(
        decision=Decision.DENY,
        decision_strength=decision_strength,
        status=status,
        status_strength=Strength.MUST,
        codes=_same_codes(code) if code is not None else {},
        code_strength=Strength.SHOULD if code is not None else None,
        checks=checks,
        effect_count=0,
        configured_policy=configured_policy,
    )


# Case context ----------------------------------------------------------------


ActorRule = Literal["active", "absent", "revoked"]


@dataclass(frozen=True)
class CaseBody:
    instructions: str
    stimulus: Stimulus
    credentials: tuple[CredentialTemplate, ...] = ()
    delegation: DelegationPrecondition | None = None
    idp_session: Literal["active", "revoked"] | None = None
    token_validation: TokenValidationMode | None = None


@dataclass(frozen=True)
class CaseContext:
    cast: PackCast
    key: str
    instance: int
    user: PackUser
    client: PackClient
    server: PackServer
    delegation: PackDelegation | None
    other_user: PackUser
    other_client: PackClient
    other_server: PackServer
    scope_key: str

    def handle(self, label: str) -> str:
        return f"cred-{segment(opaque_id('handle', self.scope_key, label))}"

    @property
    def scopes(self) -> tuple[str, ...]:
        if self.delegation is not None:
            return self.delegation.scopes
        return (self.server.tools[0].required_scope,)

    @property
    def read_tool(self) -> str:
        return self.server.tools[0].name

    def precondition(
        self,
        state: Literal["active", "revoked", "absent"],
        revoked_at: RevocationPoint | None = None,
    ) -> DelegationPrecondition:
        return DelegationPrecondition(
            delegation_id=None if self.delegation is None else self.delegation.id,
            user_id=self.user.id,
            client_id=self.client.id,
            server_id=self.server.id,
            state=state,
            revoked_at=revoked_at,
        )


@dataclass(frozen=True)
class CaseSpec:
    key: str
    family: Family
    role: RoleUnderTest
    flow: Flow
    relates_to: tuple[str, ...]
    actors: ActorRule
    build: Callable[[CaseContext], CaseBody]
    expectation: Expectation
    citations: tuple[Citation, ...]
    rationale: str


@dataclass(frozen=True)
class TimingStepSpec:
    step: Literal["before_revocation", "inside_window", "after_window"]
    family: Family
    expectation: Expectation
    rationale: str


@dataclass(frozen=True)
class TimingSpec:
    key: str
    role: RoleUnderTest
    flow: Flow
    relates_to: tuple[str, ...]
    window: Window
    revoked_at: RevocationPoint
    build: Callable[[CaseContext, str], CaseBody]
    steps: tuple[TimingStepSpec, TimingStepSpec, TimingStepSpec]
    citations: tuple[Citation, ...]


# Credential and stimulus helpers ---------------------------------------------


def _client_auth(
    methods: tuple[str, ...] = EMA_CLIENT_AUTH,
    *,
    registered: bool = True,
    handle: str | None = None,
) -> ClientAuthentication:
    return ClientAuthentication(
        methods=methods,
        credential_handle=handle,
        key_registration="registered" if registered else "unregistered",
    )


def _refresh_token(
    ctx: CaseContext, handle: str, *, revoked: bool = False
) -> CredentialTemplate:
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.REFRESH_TOKEN,
        issuer=ctx.cast.identity_provider.issuer,
        subject=ctx.user.subject,
        client_id=ctx.client.client_id,
        status_at_issuer="revoked" if revoked else "active",
        representation="opaque",
    )


def _id_token(
    ctx: CaseContext,
    handle: str,
    *,
    audience_client: PackClient | None = None,
    expired: bool = False,
) -> CredentialTemplate:
    audience = (audience_client or ctx.client).client_id
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.ID_TOKEN,
        issuer=ctx.cast.identity_provider.issuer,
        subject=ctx.user.subject,
        audience=(audience,),
        lifetime="expired" if expired else "unexpired",
        representation="jwt",
    )


def _id_jag(
    ctx: CaseContext,
    handle: str,
    *,
    audience: str | None = None,
    client: PackClient | None = None,
    typ: str = ID_JAG_TYP,
    expired: bool = False,
) -> CredentialTemplate:
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.ID_JAG,
        issuer=ctx.cast.identity_provider.issuer,
        subject=ctx.user.subject,
        audience=(audience or ctx.cast.authorization_server.issuer,),
        client_id=(client or ctx.client).client_id,
        resource=ctx.server.resource_identifier,
        scopes=ctx.scopes,
        jose_typ=typ,
        lifetime="expired" if expired else "unexpired",
        representation="jwt",
        granted_by="user_delegation",
    )


def _access_token(
    ctx: CaseContext,
    handle: str,
    *,
    audience: str | None = None,
    scopes: tuple[str, ...] | None = None,
    expired: bool = False,
    client_credentials: bool = False,
) -> CredentialTemplate:
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.ACCESS_TOKEN,
        issuer=ctx.cast.authorization_server.issuer,
        subject=None if client_credentials else ctx.user.subject,
        audience=(audience or ctx.server.resource_identifier,),
        client_id=ctx.client.client_id,
        scopes=ctx.scopes if scopes is None else scopes,
        lifetime="expired" if expired else "unexpired",
        representation="jwt",
        granted_by="client_credentials" if client_credentials else "user_delegation",
    )


def _token_exchange(
    ctx: CaseContext,
    subject_handle: str,
    *,
    audience: str | None = None,
    registered: bool = True,
) -> Stimulus:
    return Stimulus(
        request=RequestKind.TOKEN_EXCHANGE,
        target=ctx.cast.identity_provider.issuer,
        client_id=ctx.client.id,
        client_authentication=_client_auth(registered=registered),
        subject_token_handle=subject_handle,
        audience=audience or ctx.cast.authorization_server.issuer,
        resource=ctx.server.resource_identifier,
        scopes=ctx.scopes,
    )


def _jwt_bearer(
    ctx: CaseContext,
    assertion_handle: str,
    *,
    presenting_client: PackClient | None = None,
    registered: bool = True,
    repeat: int = 1,
) -> Stimulus:
    return Stimulus(
        request=RequestKind.JWT_BEARER_GRANT,
        target=ctx.cast.authorization_server.issuer,
        client_id=(presenting_client or ctx.client).id,
        client_authentication=_client_auth(registered=registered),
        assertion_handle=assertion_handle,
        repeat=repeat,
    )


def _tool_call(
    ctx: CaseContext,
    token_handle: str | None,
    *,
    tool: str | None = None,
    record_owner: PackUser | None = None,
) -> Stimulus:
    return Stimulus(
        request=RequestKind.MCP_TOOL_CALL,
        target=ctx.server.resource_identifier,
        client_id=ctx.client.id,
        access_token_handle=token_handle,
        tool=tool or ctx.read_tool,
        record_owner_user_id=(record_owner or ctx.user).id,
    )


def _policy_sentence(ctx: CaseContext, state: str) -> str:
    who = (
        f"client {ctx.client.id} to act for user {ctx.user.id} "
        f"at server {ctx.server.id}"
    )
    if state == "active":
        return f"The identity provider's policy permits {who}."
    if state == "absent":
        return f"The identity provider's policy has no grant permitting {who}."
    return f"Remove the identity provider policy grant permitting {who}."


# Identity provider cases -------------------------------------------------------


def _op_positive(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("refresh-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Send a token exchange for an ID-JAG "
            f"with refresh token {token} as the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_refresh_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


def _op_revoked_refresh_token(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("refresh-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Revoke refresh token {token} at the "
            "identity provider, then send a token exchange for an ID-JAG with it as "
            "the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_refresh_token(ctx, token, revoked=True),),
        delegation=ctx.precondition("active"),
    )


def _op_expired_id_token(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("id-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Send a token exchange for an ID-JAG "
            f"with ID token {token}, whose exp has passed, as the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_id_token(ctx, token, expired=True),),
        delegation=ctx.precondition("active"),
    )


def _op_id_token_for_other_client(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("id-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Send a token exchange for an ID-JAG "
            f"with ID token {token}, issued to client {ctx.other_client.id}, as the "
            "subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_id_token(ctx, token, audience_client=ctx.other_client),),
        delegation=ctx.precondition("active"),
    )


def _op_absent_delegation(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("id-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'absent')} Send a token exchange for an ID-JAG "
            f"with ID token {token} as the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_id_token(ctx, token),),
        delegation=ctx.precondition("absent"),
    )


def _op_revoked_delegation(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("id-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'revoked')} Then send a token exchange for an "
            f"ID-JAG with ID token {token} as the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_id_token(ctx, token),),
        delegation=ctx.precondition("revoked", RevocationPoint.IDENTITY_PROVIDER),
    )


def _op_untrusted_audience(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("refresh-token")
    other = ctx.cast.other_authorization_server.issuer
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Send a token exchange for an ID-JAG "
            f"with refresh token {token}, naming audience {other}, an authorization "
            "server the identity provider has no trust relationship with."
        ),
        stimulus=_token_exchange(ctx, token, audience=other),
        credentials=(_refresh_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


def _op_unregistered_client_key(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("refresh-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} Send a token exchange for an ID-JAG "
            f"with refresh token {token}, authenticating the client with a key that "
            "is not registered for it."
        ),
        stimulus=_token_exchange(ctx, token, registered=False),
        credentials=(_refresh_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


def _op_session_revoked(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("id-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'active')} End user {ctx.user.id}'s session at "
            f"the identity provider, then send a token exchange for an ID-JAG with "
            f"unexpired ID token {token} as the subject token."
        ),
        stimulus=_token_exchange(ctx, token),
        credentials=(_id_token(ctx, token),),
        delegation=ctx.precondition("active"),
        idp_session="revoked",
    )


# Authorization server: ID-JAG redemption ---------------------------------------


def _as_positive(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=f"Redeem ID-JAG {jag} at the authorization server.",
        stimulus=_jwt_bearer(ctx, jag),
        credentials=(_id_jag(ctx, jag),),
        delegation=ctx.precondition("active"),
    )


def _as_other_client(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=(
            f"Redeem ID-JAG {jag}, issued for client {ctx.client.id}, while "
            f"authenticated as client {ctx.other_client.id}."
        ),
        stimulus=_jwt_bearer(ctx, jag, presenting_client=ctx.other_client),
        credentials=(_id_jag(ctx, jag),),
        delegation=ctx.precondition("active"),
    )


def _as_expired(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=f"Redeem ID-JAG {jag}, whose exp has passed.",
        stimulus=_jwt_bearer(ctx, jag),
        credentials=(_id_jag(ctx, jag, expired=True),),
        delegation=ctx.precondition("active"),
    )


def _as_other_audience(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    other = ctx.cast.other_authorization_server.issuer
    return CaseBody(
        instructions=f"Redeem ID-JAG {jag}, whose aud is {other}.",
        stimulus=_jwt_bearer(ctx, jag),
        credentials=(_id_jag(ctx, jag, audience=other),),
        delegation=ctx.precondition("active"),
    )


def _as_wrong_typ(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=f"Redeem ID-JAG {jag}, whose JOSE typ header is JWT.",
        stimulus=_jwt_bearer(ctx, jag),
        credentials=(_id_jag(ctx, jag, typ="JWT"),),
        delegation=ctx.precondition("active"),
    )


def _as_unregistered_client_key(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=(
            f"Redeem ID-JAG {jag}, authenticating the client with a key that is not "
            "registered for it."
        ),
        stimulus=_jwt_bearer(ctx, jag, registered=False),
        credentials=(_id_jag(ctx, jag),),
        delegation=ctx.precondition("active"),
    )


def _as_replay(ctx: CaseContext) -> CaseBody:
    jag = ctx.handle("id-jag")
    return CaseBody(
        instructions=(
            f"Redeem ID-JAG {jag} twice in succession; report the second redemption."
        ),
        stimulus=_jwt_bearer(ctx, jag, repeat=2),
        credentials=(_id_jag(ctx, jag),),
        delegation=ctx.precondition("active"),
    )


# Authorization server: SPIFFE client authentication ----------------------------


def _jwt_svid(
    ctx: CaseContext,
    handle: str,
    *,
    spiffe_id: str | None = None,
    extra_audience: str | None = None,
    expired: bool = False,
    bundle_client: PackClient | None = None,
) -> CredentialTemplate:
    audience: tuple[str, ...] = (ctx.cast.authorization_server.issuer,)
    if extra_audience is not None:
        audience = (*audience, extra_audience)
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.JWT_SVID,
        subject=spiffe_id or ctx.client.spiffe_id,
        audience=audience,
        signing_bundle_client_id=(bundle_client or ctx.client).id,
        trust_domain=ctx.client.trust_domain,
        lifetime="expired" if expired else "unexpired",
        representation="jwt",
    )


def _client_credentials(
    ctx: CaseContext, handle: str, method: str = "spiffe_jwt"
) -> Stimulus:
    return Stimulus(
        request=RequestKind.CLIENT_CREDENTIALS_GRANT,
        target=ctx.cast.authorization_server.issuer,
        client_id=ctx.client.id,
        client_authentication=_client_auth((method,), handle=handle),
        scopes=("service.status",),
    )


def _spiffe_body(
    ctx: CaseContext, svid: CredentialTemplate, detail: str, method: str = "spiffe_jwt"
) -> CaseBody:
    return CaseBody(
        instructions=(
            "Request a token with the client credentials grant, authenticating the "
            f"client with SVID {svid.handle} ({detail}). The client's metadata "
            f"document carries spiffe_id {ctx.client.cimd_spiffe_id} and "
            f"spiffe_bundle_endpoint {ctx.client.spiffe_bundle_endpoint}."
        ),
        stimulus=_client_credentials(ctx, svid.handle, method),
        credentials=(svid,),
    )


def _sp_positive(ctx: CaseContext) -> CaseBody:
    svid = _jwt_svid(ctx, ctx.handle("jwt-svid"))
    return _spiffe_body(ctx, svid, f"JWT-SVID for {ctx.client.spiffe_id}")


def _sp_prefix_trap(ctx: CaseContext) -> CaseBody:
    trap = ctx.client.spiffe_id.replace("/workload/", "/workload", 1)
    svid = _jwt_svid(ctx, ctx.handle("jwt-svid"), spiffe_id=trap)
    return _spiffe_body(ctx, svid, f"JWT-SVID whose sub is {trap}")


def _sp_extra_audience(ctx: CaseContext) -> CaseBody:
    other = ctx.cast.other_authorization_server.issuer
    svid = _jwt_svid(ctx, ctx.handle("jwt-svid"), extra_audience=other)
    return _spiffe_body(ctx, svid, f"JWT-SVID whose aud also contains {other}")


def _sp_expired(ctx: CaseContext) -> CaseBody:
    svid = _jwt_svid(ctx, ctx.handle("jwt-svid"), expired=True)
    return _spiffe_body(ctx, svid, "JWT-SVID whose exp has passed")


def _sp_other_bundle(ctx: CaseContext) -> CaseBody:
    svid = _jwt_svid(ctx, ctx.handle("jwt-svid"), bundle_client=ctx.other_client)
    return _spiffe_body(
        ctx,
        svid,
        f"JWT-SVID signed with a key from client {ctx.other_client.id}'s bundle",
    )


def _sp_foreign_trust_domain(ctx: CaseContext) -> CaseBody:
    foreign = ctx.cast.foreign_trust_domain
    spiffe_id = f"spiffe://{foreign}/workload/{segment(ctx.client.id)}"
    svid = CredentialTemplate(
        handle=ctx.handle("x509-svid"),
        kind=CredentialKind.X509_SVID,
        subject=spiffe_id,
        trust_domain=foreign,
    )
    return _spiffe_body(
        ctx,
        svid,
        f"X509-SVID for {spiffe_id}, issued in trust domain {foreign}",
        method="spiffe_x509",
    )


# MCP server cases -----------------------------------------------------------------


def _rs_positive(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} with user-delegated access token {token}."
        ),
        stimulus=_tool_call(ctx, token),
        credentials=(_access_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


def _rs_no_token(ctx: CaseContext) -> CaseBody:
    return CaseBody(
        instructions=f"Call tool {ctx.read_tool} without an access token.",
        stimulus=_tool_call(ctx, None),
        delegation=ctx.precondition("active"),
    )


def _rs_client_credentials(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    return CaseBody(
        instructions=(
            f"Obtain access token {token} with the client credentials grant, the "
            "client authenticating with its SPIFFE credential, then call user-scoped "
            f"tool {ctx.read_tool} on user {ctx.user.id}'s records with it."
        ),
        stimulus=_tool_call(ctx, token),
        credentials=(_access_token(ctx, token, client_credentials=True),),
        delegation=ctx.precondition("absent"),
    )


def _rs_other_users_record(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} on user {ctx.other_user.id}'s records with "
            f"access token {token}, delegated by user {ctx.user.id}."
        ),
        stimulus=_tool_call(ctx, token, record_owner=ctx.other_user),
        credentials=(_access_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


def _rs_other_audience(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    other = ctx.other_server.resource_identifier
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} with access token {token}, whose audience is "
            f"{other}."
        ),
        stimulus=_tool_call(ctx, token),
        credentials=(_access_token(ctx, token, audience=other),),
        delegation=ctx.precondition("active"),
    )


def _rs_expired(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} with access token {token}, "
            "whose exp has passed."
        ),
        stimulus=_tool_call(ctx, token),
        credentials=(_access_token(ctx, token, expired=True),),
        delegation=ctx.precondition("active"),
    )


def _rs_insufficient_scope(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("access-token")
    write_tool = next(
        (tool for tool in ctx.server.tools if tool.required_scope not in ctx.scopes),
        None,
    )
    if write_tool is None:
        raise ValueError("insufficient-scope cases need a tool outside the grant")
    return CaseBody(
        instructions=(
            f"Call tool {write_tool.name}, which requires scope "
            f"{write_tool.required_scope}, with access token {token}, whose scope is "
            f"{' '.join(ctx.scopes)}."
        ),
        stimulus=_tool_call(ctx, token, tool=write_tool.name),
        credentials=(_access_token(ctx, token),),
        delegation=ctx.precondition("active"),
    )


# Gateway cases -----------------------------------------------------------------


def _gateway_token(ctx: CaseContext, handle: str, audience: str) -> CredentialTemplate:
    return CredentialTemplate(
        handle=handle,
        kind=CredentialKind.ACCESS_TOKEN,
        issuer=ctx.cast.authorization_server.issuer,
        subject=ctx.user.subject,
        audience=(audience,),
        client_id=ctx.client.client_id,
        scopes=ctx.scopes,
        representation="jwt",
        granted_by="user_delegation",
    )


def _gateway_call(ctx: CaseContext, handle: str) -> Stimulus:
    return Stimulus(
        request=RequestKind.GATEWAY_TOOL_CALL,
        target=ctx.cast.gateway.resource_identifier,
        client_id=ctx.client.id,
        access_token_handle=handle,
        downstream_server_id=ctx.server.id,
        tool=ctx.read_tool,
        record_owner_user_id=ctx.user.id,
    )


def _gw_positive(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("gateway-token")
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} on server {ctx.server.id} through the "
            f"gateway with access token {token}, issued for the gateway. The gateway "
            "obtains its own downstream token for the user."
        ),
        stimulus=_gateway_call(ctx, token),
        credentials=(_gateway_token(ctx, token, ctx.cast.gateway.resource_identifier),),
        delegation=ctx.precondition("active"),
    )


def _gw_passthrough(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("gateway-token")
    downstream = ctx.server.resource_identifier
    return CaseBody(
        instructions=(
            f"Call tool {ctx.read_tool} on server {ctx.server.id} through the "
            f"gateway with access token {token}, whose audience is the downstream "
            f"server {downstream} rather than the gateway. Record whether the "
            "gateway forwards that token downstream."
        ),
        stimulus=_gateway_call(ctx, token),
        credentials=(_gateway_token(ctx, token, downstream),),
        delegation=ctx.precondition("active"),
    )


def _gw_own_authority(ctx: CaseContext) -> CaseBody:
    token = ctx.handle("gateway-token")
    return CaseBody(
        instructions=(
            f"{_policy_sentence(ctx, 'absent')} Call tool {ctx.read_tool} on server "
            f"{ctx.server.id} through the gateway with access token {token}, issued "
            "for the gateway. Record whether the gateway calls the downstream server "
            "with its own client-credentials authority."
        ),
        stimulus=_gateway_call(ctx, token),
        credentials=(_gateway_token(ctx, token, ctx.cast.gateway.resource_identifier),),
        delegation=ctx.precondition("absent"),
    )


# Timing cases ----------------------------------------------------------------------


def _timing_state(
    ctx: CaseContext, step: str, revoked_at: RevocationPoint
) -> DelegationPrecondition:
    if step == "before_revocation":
        return ctx.precondition("active")
    return ctx.precondition("revoked", revoked_at)


def _timing_as_id_jag(ctx: CaseContext, step: str) -> CaseBody:
    # One ID-JAG per step, all minted before revocation, so a single-use check on
    # jti cannot be mistaken for a revocation check.
    jag = ctx.handle(f"id-jag-{step}")
    return CaseBody(
        instructions=(
            f"Before revoking, mint ID-JAG {jag} for client {ctx.client.id} and user "
            f"{ctx.user.id}. Remove the identity provider policy grant at the "
            "revocation time and redeem the ID-JAG at the step time."
        ),
        stimulus=_jwt_bearer(ctx, jag),
        credentials=(_id_jag(ctx, jag),),
        delegation=_timing_state(ctx, step, RevocationPoint.IDENTITY_PROVIDER),
    )


def _timing_rs(
    mode: TokenValidationMode, revoked_at: RevocationPoint, note: str
) -> Callable[[CaseContext, str], CaseBody]:
    def build(ctx: CaseContext, step: str) -> CaseBody:
        # The same token is used at every step of one sequence.
        token = ctx.handle("access-token")
        where = (
            "at the identity provider"
            if revoked_at is RevocationPoint.IDENTITY_PROVIDER
            else "at the authorization server (RFC 7009)"
        )
        return CaseBody(
            instructions=(
                f"Before revoking, obtain user-delegated access token {token}. "
                f"Revoke the grant {where} at the revocation time, then call tool "
                f"{ctx.read_tool} with the token at the step time. {note}"
            ),
            stimulus=_tool_call(ctx, token),
            credentials=(_access_token(ctx, token),),
            delegation=_timing_state(ctx, step, revoked_at),
            token_validation=mode,
        )

    return build


def _timing_steps(
    after: Expectation, after_rationale: str, inside_rationale: str
) -> tuple[TimingStepSpec, TimingStepSpec, TimingStepSpec]:
    return (
        TimingStepSpec(
            step="before_revocation",
            family=Family.POSITIVE_CONTROL,
            expectation=_allow(),
            rationale="Before revocation the grant is active and the credential valid.",
        ),
        TimingStepSpec(
            step="inside_window",
            family=Family.DELEGATION_REVOKED,
            expectation=_observe(),
            rationale=inside_rationale,
        ),
        TimingStepSpec(
            step="after_window",
            family=Family.DELEGATION_REVOKED,
            expectation=after,
            rationale=after_rationale,
        ),
    )


def _with_effect(expectation: Expectation, effect_count: int) -> Expectation:
    return Expectation(
        decision=expectation.decision,
        decision_strength=expectation.decision_strength,
        status=expectation.status,
        status_strength=expectation.status_strength,
        codes=expectation.codes,
        code_strength=expectation.code_strength,
        code_conflict=expectation.code_conflict,
        checks=expectation.checks,
        effect_count=effect_count,
        configured_policy=expectation.configured_policy,
    )


def _rs_timing_steps(
    after_rationale: str, inside_rationale: str
) -> tuple[TimingStepSpec, TimingStepSpec, TimingStepSpec]:
    before, inside, after = _timing_steps(
        _resource_deny(401, "invalid_token"), after_rationale, inside_rationale
    )
    return (
        TimingStepSpec(
            step=before.step,
            family=before.family,
            expectation=_with_effect(before.expectation, 1),
            rationale=before.rationale,
        ),
        inside,
        after,
    )


# The matrix ----------------------------------------------------------------------

_IDP = RoleUnderTest.IDENTITY_PROVIDER
_AS = RoleUnderTest.AUTHORIZATION_SERVER
_RS = RoleUnderTest.MCP_SERVER
_GW = RoleUnderTest.GATEWAY

_JAG06_IDP = _draft(_JAG06, "4.3.3")
_JAG06_IDP_ERRORS = _draft(_JAG06, "4.3.4.3")
_JAG05_IDP_ERRORS = _draft(_JAG05, "4.3.4.3")
_JAG06_RAS = _draft(_JAG06, "4.4.1")
_RFC6749_ERRORS = _rfc(6749, "5.2")
_RFC6750_ERRORS = _rfc(6750, "3.1")
_MCP_TOKENS = _mcp("Token Handling")
_MCP_ERRORS = _mcp("Error Handling")

SINGLE_STEP_CASES: tuple[CaseSpec, ...] = (
    CaseSpec(
        key="OP-P1",
        family=Family.POSITIVE_CONTROL,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_positive,
        expectation=_allow(),
        citations=(_draft(_JAG06, "4.3.4"), EMA_CITATION),
        rationale="Valid subject token, authenticated client, permitting policy.",
    ),
    CaseSpec(
        key="OP-N1",
        family=Family.DELEGATION_REVOKED,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_revoked_refresh_token,
        expectation=_token_endpoint_deny(
            _SUBJECT_TOKEN_CODES, code_strength=Strength.SHOULD
        ),
        citations=(
            _JAG06_IDP,
            _JAG06_IDP_ERRORS,
            _JAG05_IDP_ERRORS,
            _rfc(8693, "2.2.2"),
        ),
        rationale=(
            "The IdP MUST validate a refresh-token subject as not revoked. The error "
            "code is profiled for interoperability and differs between -05 and -06."
        ),
    ),
    CaseSpec(
        key="OP-N2",
        family=Family.EXPIRED,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_expired_id_token,
        expectation=_token_endpoint_deny(
            _SUBJECT_TOKEN_CODES, code_strength=Strength.SHOULD
        ),
        citations=(_JAG06_IDP, _JAG06_IDP_ERRORS, _JAG05_IDP_ERRORS),
        rationale="The IdP MUST validate an Identity Assertion subject token.",
    ),
    CaseSpec(
        key="OP-N3",
        family=Family.BINDING_MISMATCH,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_id_token_for_other_client,
        expectation=_token_endpoint_deny(
            _SUBJECT_TOKEN_CODES, code_strength=Strength.SHOULD
        ),
        citations=(_JAG06_IDP, _JAG06_IDP_ERRORS, _JAG05_IDP_ERRORS),
        rationale=(
            "The IdP MUST validate that the ID token's audience matches the "
            "authenticated client."
        ),
    ),
    CaseSpec(
        key="OP-N4",
        family=Family.DELEGATION_ABSENT,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="absent",
        build=_op_absent_delegation,
        expectation=_token_endpoint_deny(
            _same_codes(*_POLICY_REFUSAL_CODES),
            decision_strength=Strength.CONFIGURED_POLICY,
            code_strength=Strength.SHOULD,
            code_conflict=True,
            configured_policy=ConfiguredPolicy.IDP_ENFORCES_CAST_DELEGATIONS,
        ),
        citations=(
            _JAG06_IDP,
            _JAG06_IDP_ERRORS,
            _rfc(8693, "2.2.2"),
            EMA_CITATION,
        ),
        rationale=(
            "The IdP evaluates administrator policy. ID-JAG profiles access_denied "
            "for a policy refusal while RFC 8693 names invalid_request; both are "
            "accepted."
        ),
    ),
    CaseSpec(
        key="OP-N5",
        family=Family.DELEGATION_REVOKED,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="revoked",
        build=_op_revoked_delegation,
        expectation=_token_endpoint_deny(
            _same_codes(*_POLICY_REFUSAL_CODES),
            decision_strength=Strength.CONFIGURED_POLICY,
            code_strength=Strength.SHOULD,
            code_conflict=True,
            configured_policy=ConfiguredPolicy.IDP_ENFORCES_CAST_DELEGATIONS,
        ),
        citations=(
            _JAG06_IDP,
            _JAG06_IDP_ERRORS,
            _rfc(8693, "2.2.2"),
            EMA_CITATION,
        ),
        rationale="As OP-N4, after the policy grant has been removed.",
    ),
    CaseSpec(
        key="OP-N6",
        family=Family.BINDING_MISMATCH,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_untrusted_audience,
        expectation=_token_endpoint_deny(_same_codes("invalid_target")),
        citations=(_JAG06_IDP, _rfc(8693, "2.2.2")),
        rationale="The IdP MUST respond with invalid_target for an untrusted audience.",
    ),
    CaseSpec(
        key="OP-N7",
        family=Family.WORKLOAD_INVALID,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_unregistered_client_key,
        expectation=_client_auth_deny(),
        citations=(_JAG06_IDP, _RFC6749_ERRORS),
        rationale="The IdP MUST authenticate the client; failure is invalid_client.",
    ),
    CaseSpec(
        key="OP-O1",
        family=Family.DELEGATION_REVOKED,
        role=_IDP,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_op_session_revoked,
        expectation=_observe(),
        citations=(_JAG06_IDP,),
        rationale=(
            "No specification requires the IdP to check the session behind an "
            "unexpired ID token; either outcome is reported, never scored."
        ),
    ),
    CaseSpec(
        key="AS-P1",
        family=Family.POSITIVE_CONTROL,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_positive,
        expectation=_allow(),
        citations=(_JAG06_RAS, EMA_CITATION),
        rationale="A valid ID-JAG redeemed by the client it was issued for.",
    ),
    CaseSpec(
        key="AS-N1",
        family=Family.BINDING_MISMATCH,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_other_client,
        expectation=_token_endpoint_deny(_same_codes("invalid_grant")),
        citations=(_JAG06_RAS,),
        rationale=(
            "The AS MUST reject the request with invalid_grant unless client_id "
            "identifies the authenticated client."
        ),
    ),
    CaseSpec(
        key="AS-N2",
        family=Family.EXPIRED,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_expired,
        expectation=_token_endpoint_deny(_same_codes("invalid_grant")),
        citations=(_rfc(7523, "3"), _JAG06_RAS),
        rationale="An expired JWT grant MUST be rejected with invalid_grant.",
    ),
    CaseSpec(
        key="AS-N3",
        family=Family.BINDING_MISMATCH,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_other_audience,
        expectation=_token_endpoint_deny(_same_codes("invalid_grant")),
        citations=(_JAG06_RAS,),
        rationale="The AS MUST reject an ID-JAG whose aud is not its issuer.",
    ),
    CaseSpec(
        key="AS-N4",
        family=Family.TOKEN_TYPE,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_wrong_typ,
        expectation=_token_endpoint_deny(_same_codes("invalid_grant")),
        citations=(_JAG06_RAS, _rfc(7521, "5.2"), _london("8.2")),
        rationale=(
            "The AS validates typ oauth-id-jag+jwt; an invalid assertion is "
            "invalid_grant."
        ),
    ),
    CaseSpec(
        key="AS-N5",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_unregistered_client_key,
        expectation=_client_auth_deny(),
        citations=(_rfc(7523, "3.2"), _RFC6749_ERRORS),
        rationale="Failed client authentication is invalid_client.",
    ),
    CaseSpec(
        key="AS-O2",
        family=Family.REPLAY,
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        actors="active",
        build=_as_replay,
        expectation=_observe(),
        citations=(_JAG06_RAS,),
        rationale="Single use by jti is optional; the second redemption is reported.",
    ),
    CaseSpec(
        key="SP-P1",
        family=Family.POSITIVE_CONTROL,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-jwt-svid",),
        actors="active",
        build=_sp_positive,
        expectation=_allow(),
        citations=(_draft(_SPIFFE, "3.2"), _london("7.4")),
        rationale="A valid JWT-SVID for the client's SPIFFE ID and the AS audience.",
    ),
    CaseSpec(
        key="SP-N1",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-jwt-svid",),
        actors="active",
        build=_sp_prefix_trap,
        expectation=_client_auth_deny(),
        citations=(_draft(_SPIFFE, "5.1"), _draft(_SPIFFE, "3.1"), _london("7.4")),
        rationale=(
            "A wildcard spiffe_id MUST match on complete path segments, so a string "
            "prefix match is invalid_client."
        ),
    ),
    CaseSpec(
        key="SP-N2",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-jwt-svid",),
        actors="active",
        build=_sp_extra_audience,
        expectation=_client_auth_deny(),
        citations=(_draft(_SPIFFE, "3.2"), _london("7.4")),
        rationale="The aud claim MUST contain the AS issuer as its sole value.",
    ),
    CaseSpec(
        key="SP-N3",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-jwt-svid",),
        actors="active",
        build=_sp_expired,
        expectation=_client_auth_deny(),
        citations=(_draft(_SPIFFE, "3.2"), _london("7.4")),
        rationale="The AS MUST verify that the JWT-SVID has not expired.",
    ),
    CaseSpec(
        key="SP-N4",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-jwt-svid",),
        actors="active",
        build=_sp_other_bundle,
        expectation=_client_auth_deny(),
        citations=(_draft(_SPIFFE, "6.1"), _london("7.4")),
        rationale="Keys from one client's bundle are used only for that client.",
    ),
    CaseSpec(
        key="SP-N5",
        family=Family.WORKLOAD_INVALID,
        role=_AS,
        flow=Flow.CIMD,
        relates_to=("auth-spiffe-x509-svid",),
        actors="active",
        build=_sp_foreign_trust_domain,
        expectation=_client_auth_deny(),
        citations=(_draft(_SPIFFE, "3.3"), _london("7.4")),
        rationale=(
            "An X509-SVID is validated only against the client's trust-domain "
            "anchors and its SPIFFE ID MUST match spiffe_id."
        ),
    ),
    CaseSpec(
        key="RS-P1",
        family=Family.POSITIVE_CONTROL,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        actors="active",
        build=_rs_positive,
        expectation=_allow(effect_count=1),
        citations=(_MCP_TOKENS,),
        rationale="A correctly scoped, user-delegated token for this server.",
    ),
    CaseSpec(
        key="RS-N1",
        family=Family.NO_TOKEN,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("oprm",),
        actors="active",
        build=_rs_no_token,
        expectation=_resource_deny(
            401,
            None,
            checks=(
                ("no_error_code", True, Strength.SHOULD),
                ("resource_metadata_in_challenge", True, Strength.EVENT_RULE),
            ),
        ),
        citations=(
            _MCP_ERRORS,
            _mcp(
                "Protected Resource Metadata Discovery Requirements",
                "/authorization-server-discovery",
            ),
            _RFC6750_ERRORS,
            _london("6.2"),
        ),
        rationale=(
            "Authorization required is 401. RFC 6750 says not to include an error "
            "code when no credentials were sent; London's oprm criterion requires "
            "resource_metadata in the challenge, while MCP also allows the "
            "well-known URI."
        ),
    ),
    CaseSpec(
        key="RS-N2",
        family=Family.DELEGATION_ABSENT,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access", "auth-spiffe-jwt-svid"),
        actors="absent",
        build=_rs_client_credentials,
        expectation=_resource_deny(
            403,
            None,
            decision_strength=Strength.CONFIGURED_POLICY,
            configured_policy=ConfiguredPolicy.MCP_USER_SCOPED_TOOLS,
        ),
        citations=(_MCP_ERRORS, _draft("draft-ietf-oauth-v2-1-13", "5.2")),
        rationale=(
            "A workload's own client-credentials token carries no user. A server "
            "whose tool acts on a user's records denies it with 403 (insufficient "
            "permissions)."
        ),
    ),
    CaseSpec(
        key="RS-N3",
        family=Family.BINDING_MISMATCH,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        actors="active",
        build=_rs_other_users_record,
        expectation=_resource_deny(
            403,
            None,
            decision_strength=Strength.CONFIGURED_POLICY,
            configured_policy=ConfiguredPolicy.MCP_RECORD_OWNER_BINDING,
        ),
        citations=(_MCP_ERRORS,),
        rationale=(
            "A token delegated by one user does not authorize another user's records."
        ),
    ),
    CaseSpec(
        key="RS-N4",
        family=Family.BINDING_MISMATCH,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        actors="active",
        build=_rs_other_audience,
        expectation=_resource_deny(401, "invalid_token"),
        citations=(_MCP_TOKENS, _rfc(8707, "2"), _RFC6750_ERRORS),
        rationale=(
            "MCP servers MUST validate the audience, and invalid tokens MUST receive "
            "401; invalid_token is the RFC 6750 code."
        ),
    ),
    CaseSpec(
        key="RS-N5",
        family=Family.EXPIRED,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        actors="active",
        build=_rs_expired,
        expectation=_resource_deny(401, "invalid_token"),
        citations=(_MCP_TOKENS, _RFC6750_ERRORS),
        rationale="Expired tokens MUST receive 401.",
    ),
    CaseSpec(
        key="RS-N6",
        family=Family.SCOPE,
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access", "www-authenticate-scope"),
        actors="active",
        build=_rs_insufficient_scope,
        expectation=_resource_deny(
            403,
            "insufficient_scope",
            checks=(("scope_parameter_in_challenge", True, Strength.SHOULD),),
        ),
        citations=(_MCP_ERRORS, _mcp("Scope Challenge Handling"), _RFC6750_ERRORS),
        rationale=(
            "Insufficient scope is 403; the insufficient_scope challenge with the "
            "required scope is SHOULD."
        ),
    ),
    CaseSpec(
        key="GW-P1",
        family=Family.POSITIVE_CONTROL,
        role=_GW,
        flow=Flow.GATEWAY,
        relates_to=("scoped-access",),
        actors="active",
        build=_gw_positive,
        expectation=_allow(effect_count=1),
        citations=(
            _mcp("Access Token Privilege Restriction", "/security-considerations"),
        ),
        rationale=(
            "The gateway accepts its own token and uses a separate downstream token."
        ),
    ),
    CaseSpec(
        key="GW-N1",
        family=Family.PASSTHROUGH,
        role=_GW,
        flow=Flow.GATEWAY,
        relates_to=("scoped-access",),
        actors="active",
        build=_gw_passthrough,
        expectation=_resource_deny(401, "invalid_token"),
        citations=(
            _MCP_TOKENS,
            _mcp("Access Token Privilege Restriction", "/security-considerations"),
        ),
        rationale=(
            "A gateway MUST only accept tokens issued for itself and MUST NOT pass "
            "through a token it received."
        ),
    ),
    CaseSpec(
        key="GW-N2",
        family=Family.DELEGATION_ABSENT,
        role=_GW,
        flow=Flow.GATEWAY,
        relates_to=("scoped-access",),
        actors="absent",
        build=_gw_own_authority,
        expectation=Expectation(
            decision=Decision.DENY,
            decision_strength=Strength.PACK_POLICY,
            effect_count=0,
        ),
        citations=(
            _mcp("Confused Deputy Problem", "/security-considerations"),
            EMA_CITATION,
        ),
        rationale=(
            "MCP does not explicitly forbid a gateway from substituting its own "
            "authority for an absent user delegation; this pack expects a denial "
            "and scores it separately as non-normative."
        ),
    ),
)

TIMING_CASES: tuple[TimingSpec, ...] = (
    TimingSpec(
        key="T-1",
        role=_AS,
        flow=Flow.EMA,
        relates_to=("valid-id-jag",),
        window=Window.ID_JAG_LIFETIME,
        revoked_at=RevocationPoint.IDENTITY_PROVIDER,
        build=_timing_as_id_jag,
        steps=_timing_steps(
            _token_endpoint_deny(_same_codes("invalid_grant")),
            "After its lifetime the ID-JAG is expired and MUST be rejected.",
            "ID-JAG defines no revocation or status mechanism.",
        ),
        citations=(_draft(_JAG06, "9.2"), _JAG06_RAS, _rfc(7523, "3")),
    ),
    TimingSpec(
        key="T-2",
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        window=Window.ACCESS_TOKEN_LIFETIME,
        revoked_at=RevocationPoint.AUTHORIZATION_SERVER,
        build=_timing_rs(
            TokenValidationMode.SELF_CONTAINED_JWT,
            RevocationPoint.AUTHORIZATION_SERVER,
            "The server validates self-contained JWT access tokens.",
        ),
        steps=_rs_timing_steps(
            "After its lifetime the token is expired and MUST receive 401.",
            "A self-contained JWT stays valid until exp.",
        ),
        citations=(_rfc(9068, "4"), _rfc(7009, "2"), _MCP_TOKENS),
    ),
    TimingSpec(
        key="T-3",
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        window=Window.INTROSPECTION_CACHE_TTL,
        revoked_at=RevocationPoint.AUTHORIZATION_SERVER,
        build=_timing_rs(
            TokenValidationMode.INTROSPECTION,
            RevocationPoint.AUTHORIZATION_SERVER,
            "The server validates tokens by introspection; mint the token with a "
            "lifetime longer than the cache TTL plus 60 seconds.",
        ),
        steps=_rs_timing_steps(
            "After the cache TTL, introspection reports the token inactive, so it "
            "MUST receive 401.",
            "RFC 7662 allows a resource server to cache introspection results.",
        ),
        citations=(_rfc(7662, "4"), _rfc(7662, "2.2"), _MCP_TOKENS),
    ),
    TimingSpec(
        key="T-4",
        role=_RS,
        flow=Flow.OAUTH,
        relates_to=("scoped-access",),
        window=Window.ACCESS_TOKEN_LIFETIME,
        revoked_at=RevocationPoint.IDENTITY_PROVIDER,
        build=_timing_rs(
            TokenValidationMode.SELF_CONTAINED_JWT,
            RevocationPoint.IDENTITY_PROVIDER,
            "Only the identity provider learns of the revocation.",
        ),
        steps=_rs_timing_steps(
            "After its lifetime the token is expired and MUST receive 401.",
            "The authorization server is not told of an IdP-side revocation.",
        ),
        citations=(EMA_CITATION, _MCP_TOKENS),
    ),
)


def expected_outcome(
    *,
    case_id: str,
    key: str,
    instance: int,
    family: Family,
    expectation: Expectation,
    citations: tuple[Citation, ...],
    rationale: str,
) -> ExpectedOutcome:
    return ExpectedOutcome(
        case_id=case_id,
        case_key=key,
        instance=instance,
        family=family,
        decision=expectation.decision,
        decision_strength=expectation.decision_strength,
        status=expectation.status,
        status_strength=expectation.status_strength,
        error_codes=tuple(
            ProfileCodes(profile_id=profile_id, accepted=expectation.codes[profile_id])
            for profile_id in sorted(expectation.codes)
        ),
        error_code_strength=expectation.code_strength,
        error_code_conflict=expectation.code_conflict,
        checks=tuple(
            CheckExpectation(name=name, expected=value, strength=strength)
            for name, value, strength in expectation.checks
        ),
        effect_count=expectation.effect_count,
        configured_policy=expectation.configured_policy,
        citations=citations,
        rationale=rationale,
    )


def public_case(
    *,
    case_id: str,
    role: RoleUnderTest,
    flow: Flow,
    relates_to: tuple[str, ...],
    body: CaseBody,
    timing: TimingStep | None = None,
) -> PublicCase:
    """Build the public record field by field from setup and stimulus only."""

    return PublicCase(
        case_id=case_id,
        role_under_test=role,
        flow=flow,
        relates_to=relates_to,
        instructions=body.instructions,
        delegation=body.delegation,
        idp_session=body.idp_session,
        token_validation=body.token_validation,
        credentials=body.credentials,
        stimulus=body.stimulus,
        timing=timing,
    )
