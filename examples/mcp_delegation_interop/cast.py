"""Derive the pack's protocol cast from a generated world's public tree only.

Humans become users, logical agents with their runtimes become MCP client workloads,
resources become MCP servers, and delegation grants become identity-provider policy
grants. Every derived identifier is an opaque, deterministic UUID5 value under the
pack's own namespace, and every host name is under a reserved ``.example`` domain.
"""

from __future__ import annotations

from uuid import UUID, uuid5

from synthworld.agentic.enterprise.generated_models import (
    EnterpriseAgenticGeneratedPublicV1,
)
from synthworld.agentic.models import (
    DelegationGranted,
    DelegationRevoked,
    PrincipalKind,
    Runtime,
    RuntimeSpawned,
)
from synthworld.enterprise.canonical import encode_parts

from .models import (
    PACK_VERSION,
    PackCast,
    PackClient,
    PackDelegation,
    PackGateway,
    PackIssuer,
    PackServer,
    PackTool,
    PackUser,
)

PACK_NAMESPACE = UUID("96f319b2-8c3d-528c-9aa9-5fe372eb0fc8")
TRUST_DOMAIN_PARENT = "asteria.example"
FOREIGN_TRUST_DOMAIN = "elsewhere.example"
IDENTITY_PROVIDER_ISSUER = "https://idp.asteria.example"
AUTHORIZATION_SERVER_ISSUER = "https://as.asteria.example"
OTHER_AUTHORIZATION_SERVER_ISSUER = "https://as.elsewhere.example"
GATEWAY_RESOURCE = f"https://gateway.{TRUST_DOMAIN_PARENT}/mcp"
_CLIENTS = f"https://clients.{TRUST_DOMAIN_PARENT}"
GATEWAY_CLIENT_ID = f"{_CLIENTS}/gateway/client.json"

# SynthWorld capability actions and the fictional OAuth scope and MCP tool that
# stand for each of them.
_ACTION_SCOPES = {"read": "records.read", "write": "records.write"}
_ACTION_TOOLS = {"read": "read_record", "write": "update_record"}


def opaque_id(kind: str, *parts: str) -> str:
    """Return a deterministic opaque identifier under the pack namespace."""

    return str(uuid5(PACK_NAMESPACE, encode_parts((PACK_VERSION, kind, *parts))))


def segment(identifier: str) -> str:
    """Return a short, URL-safe, opaque segment derived from an identifier."""

    return identifier.replace("-", "")[:12]


def scope_for_action(action: str) -> str:
    try:
        return _ACTION_SCOPES[action]
    except KeyError as error:
        raise ValueError(f"no pack scope for SynthWorld action {action!r}") from error


def build_cast(world: EnterpriseAgenticGeneratedPublicV1) -> PackCast:
    """Build the protocol cast from public world data, in canonical order."""

    bundle = world.benchmark
    snapshot = bundle.snapshot
    humans = sorted(
        (item for item in snapshot.principals if item.kind is PrincipalKind.HUMAN),
        key=lambda item: item.id,
    )
    users = tuple(
        PackUser(
            id=opaque_id("user", human.id),
            display_name=human.display_name,
            subject=f"user-{segment(opaque_id('subject', human.id))}",
            source_principal_id=human.id,
        )
        for human in humans
    )
    user_by_principal = {user.source_principal_id: user for user in users}

    runtimes: dict[str, Runtime] = {}
    for event in bundle.events:
        if isinstance(event.payload, RuntimeSpawned):
            runtime = event.payload.runtime
            runtimes.setdefault(runtime.logical_agent_id, runtime)

    clients: list[PackClient] = []
    for agent in sorted(snapshot.agents, key=lambda item: item.id):
        if agent.id not in runtimes:
            raise ValueError("every logical agent needs a spawned runtime")
        runtime = runtimes[agent.id]
        client_key = opaque_id("client", agent.id)
        trust_domain = f"agent-{segment(client_key)}.{TRUST_DOMAIN_PARENT}"
        workload = segment(opaque_id("workload", runtime.runtime_principal_id))
        clients.append(
            PackClient(
                id=client_key,
                display_name=agent.display_name,
                client_id=f"{_CLIENTS}/{segment(client_key)}/client.json",
                trust_domain=trust_domain,
                spiffe_id=f"spiffe://{trust_domain}/workload/{workload}",
                cimd_spiffe_id=f"spiffe://{trust_domain}/workload/*",
                spiffe_bundle_endpoint=f"https://bundle.{trust_domain}/",
                source_agent_id=agent.id,
                source_runtime_principal_id=runtime.runtime_principal_id,
            )
        )
    client_by_agent = {client.source_agent_id: client for client in clients}

    servers: list[PackServer] = []
    for resource in sorted(snapshot.resources, key=lambda item: item.id):
        server_key = opaque_id("server", resource.id)
        tools = tuple(
            PackTool(
                name=_ACTION_TOOLS[action],
                required_scope=scope_for_action(action),
                user_scoped=True,
            )
            for action in sorted(resource.actions)
            if action in _ACTION_TOOLS
        )
        servers.append(
            PackServer(
                id=server_key,
                display_name=resource.display_name,
                resource_identifier=(
                    f"https://mcp-{segment(server_key)}.{TRUST_DOMAIN_PARENT}/mcp"
                ),
                tools=tools,
                source_resource_id=resource.id,
            )
        )
    server_by_resource = {server.source_resource_id: server for server in servers}

    revoked_at = {
        event.payload.delegation_id: event.event_index
        for event in bundle.events
        if isinstance(event.payload, DelegationRevoked)
    }
    delegations: list[PackDelegation] = []
    for event in bundle.events:
        if not isinstance(event.payload, DelegationGranted):
            continue
        delegation = event.payload.delegation
        user = user_by_principal.get(delegation.originating_principal_id)
        if user is None:
            raise ValueError("every delegation must originate with a human")
        client = client_by_agent[delegation.grantee_agent_id]
        scopes = tuple(
            sorted(scope_for_action(a) for a in delegation.capability.actions)
        )
        for resource_id in delegation.capability.resource_ids:
            server = server_by_resource[resource_id]
            delegations.append(
                PackDelegation(
                    id=opaque_id("delegation", delegation.id, resource_id),
                    user_id=user.id,
                    client_id=client.id,
                    server_id=server.id,
                    scopes=scopes,
                    source_delegation_id=delegation.id,
                    source_revoked_at_event_index=revoked_at.get(delegation.id),
                )
            )

    return PackCast(
        foreign_trust_domain=FOREIGN_TRUST_DOMAIN,
        identity_provider=PackIssuer(
            label="Fictional enterprise identity provider",
            issuer=IDENTITY_PROVIDER_ISSUER,
        ),
        authorization_server=PackIssuer(
            label="Fictional MCP authorization server",
            issuer=AUTHORIZATION_SERVER_ISSUER,
        ),
        other_authorization_server=PackIssuer(
            label="Fictional unrelated authorization server",
            issuer=OTHER_AUTHORIZATION_SERVER_ISSUER,
        ),
        users=users,
        clients=tuple(clients),
        servers=tuple(servers),
        gateway=PackGateway(
            resource_identifier=GATEWAY_RESOURCE,
            client_id=GATEWAY_CLIENT_ID,
        ),
        delegations=tuple(sorted(delegations, key=lambda item: item.id)),
    )
