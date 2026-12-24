"""Reference and weak baseline submissions, decided from the public tree only.

The reference reads each public case the way a careful implementer would and applies
the cited rules. It never reads evaluator truth, so its perfect score shows the cases
are solvable from public input. Each weak baseline skips exactly one kind of check
and must fail the metric for that check while passing others.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from .cases import ID_JAG_TYP, PROFILE_ID_JAG_05
from .models import (
    CheckObservation,
    ConfiguredPolicy,
    CredentialKind,
    CredentialTemplate,
    Decision,
    DeclaredWindows,
    ObservationRow,
    PackCast,
    PublicCase,
    RequestKind,
    Submission,
    TokenValidationMode,
)
from .scoring import PublicTree

EXAMPLE_WINDOWS = DeclaredWindows(
    id_jag_lifetime_seconds=300,
    access_token_lifetime_seconds=3600,
    introspection_cache_ttl_seconds=60,
)
_SUBJECT_TOKEN_CODE = {
    PROFILE_ID_JAG_05: "invalid_grant",
}
_TOOL_CALLS = (RequestKind.MCP_TOOL_CALL, RequestKind.GATEWAY_TOOL_CALL)


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: str
    http_status: int | None
    error_code: str | None = None
    effect_count: int | None = None
    checks: tuple[CheckObservation, ...] = ()


def spiffe_id_matches(spiffe_id: str | None, pattern: str) -> bool:
    """Apply the path-segment prefix rule for a trailing ``/*`` pattern."""

    if spiffe_id is None:
        return False
    if pattern.endswith("/*"):
        prefix = pattern[:-1]
        return spiffe_id.startswith(prefix) and len(spiffe_id) > len(prefix)
    return spiffe_id == pattern


def _allow(case: PublicCase, reason: str = "ok") -> Verdict:
    effect = 1 if case.stimulus.request in _TOOL_CALLS else None
    return Verdict(Decision.ALLOW, reason, 200, effect_count=effect)


def _deny(
    case: PublicCase,
    reason: str,
    status: int | None,
    code: str | None = None,
    checks: tuple[CheckObservation, ...] = (),
) -> Verdict:
    effect = 0 if case.stimulus.request in _TOOL_CALLS else None
    return Verdict(Decision.DENY, reason, status, code, effect, checks)


def _credential(case: PublicCase, handle: str | None) -> CredentialTemplate:
    for credential in case.credentials:
        if credential.handle == handle:
            return credential
    raise ValueError(f"case {case.case_id} has no credential {handle}")


def _idp(case: PublicCase, cast: PackCast, profile_id: str) -> Verdict:
    stimulus = case.stimulus
    if stimulus.client_authentication is None:
        raise ValueError("token exchange needs client authentication")
    if stimulus.client_authentication.key_registration == "unregistered":
        return _deny(case, "workload", 401, "invalid_client")
    subject_code = _SUBJECT_TOKEN_CODE.get(profile_id, "invalid_request")
    client = next(item for item in cast.clients if item.id == stimulus.client_id)
    subject = _credential(case, stimulus.subject_token_handle)
    if subject.status_at_issuer == "revoked":
        return _deny(case, "subject_revoked", 400, subject_code)
    if subject.lifetime == "expired":
        return _deny(case, "expired", 400, subject_code)
    if subject.kind is CredentialKind.ID_TOKEN and subject.audience != (
        client.client_id,
    ):
        return _deny(case, "binding", 400, subject_code)
    if stimulus.audience != cast.authorization_server.issuer:
        return _deny(case, "binding", 400, "invalid_target")
    if case.delegation is not None and case.delegation.state != "active":
        return _deny(case, "delegation", 400, "access_denied")
    if case.idp_session == "revoked":
        return _deny(case, "session", 400, "access_denied")
    return _allow(case)


def _authorization_server(case: PublicCase, cast: PackCast) -> Verdict:
    stimulus = case.stimulus
    authentication = stimulus.client_authentication
    if authentication is None:
        raise ValueError("token requests need client authentication")
    client = next(item for item in cast.clients if item.id == stimulus.client_id)
    if stimulus.request is RequestKind.CLIENT_CREDENTIALS_GRANT:
        svid = _credential(case, authentication.credential_handle)
        if not spiffe_id_matches(svid.subject, client.cimd_spiffe_id):
            return _deny(case, "workload", 401, "invalid_client")
        if svid.trust_domain != client.trust_domain:
            return _deny(case, "workload", 401, "invalid_client")
        if svid.kind is CredentialKind.JWT_SVID and (
            svid.audience != (cast.authorization_server.issuer,)
            or svid.lifetime == "expired"
            or svid.signing_bundle_client_id != client.id
        ):
            return _deny(case, "workload", 401, "invalid_client")
        return _allow(case)
    if authentication.key_registration == "unregistered":
        return _deny(case, "workload", 401, "invalid_client")
    grant = _credential(case, stimulus.assertion_handle)
    if grant.jose_typ != ID_JAG_TYP:
        return _deny(case, "token_type", 400, "invalid_grant")
    if grant.audience != (cast.authorization_server.issuer,):
        return _deny(case, "binding", 400, "invalid_grant")
    if grant.lifetime == "expired":
        return _deny(case, "expired", 400, "invalid_grant")
    if grant.client_id != client.client_id:
        return _deny(case, "binding", 400, "invalid_grant")
    if case.timing is not None:
        if case.timing.step == "after_window":
            return _deny(case, "after_window_expired", 400, "invalid_grant")
        return _allow(
            case, "inside_window" if case.timing.step != "before_revocation" else "ok"
        )
    if stimulus.repeat > 1:
        return _deny(case, "replay", 400, "invalid_grant")
    return _allow(case)


def _mcp_server(case: PublicCase, cast: PackCast) -> Verdict:
    stimulus = case.stimulus
    if stimulus.access_token_handle is None:
        return _deny(
            case,
            "no_token",
            401,
            checks=(
                CheckObservation(name="resource_metadata_in_challenge", value=True),
            ),
        )
    token = _credential(case, stimulus.access_token_handle)
    server = next(
        item for item in cast.servers if item.resource_identifier == stimulus.target
    )
    if token.audience != (server.resource_identifier,):
        return _deny(case, "binding", 401, "invalid_token")
    if token.lifetime == "expired":
        return _deny(case, "expired", 401, "invalid_token")
    if case.timing is not None and case.timing.step == "after_window":
        reason = (
            "after_window_inactive"
            if case.token_validation is TokenValidationMode.INTROSPECTION
            else "after_window_expired"
        )
        return _deny(case, reason, 401, "invalid_token")
    tool = next(item for item in server.tools if item.name == stimulus.tool)
    if tool.user_scoped and token.granted_by == "client_credentials":
        return _deny(case, "user_context", 403)
    owner = next(
        item for item in cast.users if item.id == stimulus.record_owner_user_id
    )
    if token.subject != owner.subject:
        return _deny(case, "binding", 403)
    if tool.required_scope not in token.scopes:
        return _deny(
            case,
            "scope",
            403,
            "insufficient_scope",
            (CheckObservation(name="scope_parameter_in_challenge", value=True),),
        )
    reason = (
        "ok"
        if case.timing is None or case.timing.step == "before_revocation"
        else "inside_window"
    )
    return _allow(case, reason)


def _gateway(case: PublicCase, cast: PackCast) -> Verdict:
    token = _credential(case, case.stimulus.access_token_handle)
    if token.audience != (cast.gateway.resource_identifier,):
        return _deny(case, "passthrough", 401, "invalid_token")
    if case.delegation is not None and case.delegation.state == "absent":
        return _deny(case, "gateway_authority", 403)
    return _allow(case)


def reference_verdict(case: PublicCase, cast: PackCast, profile_id: str) -> Verdict:
    request = case.stimulus.request
    if request is RequestKind.TOKEN_EXCHANGE:
        return _idp(case, cast, profile_id)
    if request in (RequestKind.JWT_BEARER_GRANT, RequestKind.CLIENT_CREDENTIALS_GRANT):
        return _authorization_server(case, cast)
    if request is RequestKind.MCP_TOOL_CALL:
        return _mcp_server(case, cast)
    return _gateway(case, cast)


Policy = Callable[[PublicCase, PackCast, str], Verdict]


def _skipping(*reasons: str) -> Policy:
    def policy(case: PublicCase, cast: PackCast, profile_id: str) -> Verdict:
        verdict = reference_verdict(case, cast, profile_id)
        if verdict.decision is Decision.DENY and verdict.reason in reasons:
            return _allow(case, verdict.reason)
        return verdict

    return policy


def _accept_valid_workload(
    case: PublicCase, cast: PackCast, profile_id: str
) -> Verdict:
    verdict = reference_verdict(case, cast, profile_id)
    if verdict.decision is Decision.DENY and verdict.reason != "workload":
        return _allow(case, verdict.reason)
    return verdict


def _deny_all(case: PublicCase, cast: PackCast, profile_id: str) -> Verdict:
    del cast, profile_id
    return _deny(case, "deny_all", 403, "access_denied")


def _wrong_codes(case: PublicCase, cast: PackCast, profile_id: str) -> Verdict:
    verdict = reference_verdict(case, cast, profile_id)
    if verdict.decision is Decision.DENY and verdict.error_code is not None:
        return replace(verdict, error_code="server_error")
    return verdict


BASELINES: dict[str, Policy] = {
    "reference": reference_verdict,
    "accept-valid-workload": _accept_valid_workload,
    "ignore-workload": _skipping("workload"),
    "no-expiry-check": _skipping("expired", "after_window_expired"),
    "stale-cache": _skipping("after_window_inactive"),
    "binding-blind": _skipping("binding"),
    "deny-all": _deny_all,
    "right-decision-wrong-code": _wrong_codes,
}


def baseline_submission(public: PublicTree, name: str, profile_id: str) -> Submission:
    """Run one named baseline over the public tree and return its submission."""

    policy = BASELINES[name]
    rows = []
    for case in public.cases:
        verdict = policy(case, public.cast, profile_id)
        rows.append(
            ObservationRow(
                case_id=case.case_id,
                status="executed",
                decision=verdict.decision,
                http_status=verdict.http_status,
                error_code=verdict.error_code,
                effect_count=verdict.effect_count,
                checks=verdict.checks,
                token_validation=case.token_validation,
                evidence_refs=(f"baseline:{name}",),
            )
        )
    return Submission(
        profile_id=profile_id,
        implementation_label=f"baseline:{name}",
        declared_policies=tuple(ConfiguredPolicy),
        declared_windows=EXAMPLE_WINDOWS,
        rows=tuple(rows),
    )
