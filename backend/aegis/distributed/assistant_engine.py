"""Deterministic orchestration planning.

Plans are descriptions, never permission grants.
"""

from types import MappingProxyType

from aegis.services.agents.registry import (
    CAPABILITIES,
    resolve_capability,
)


WORKFLOW_TOOLS = MappingProxyType({
    "memory_context": "memory.context",
    "company_summary": "career.company_summary",
    "match_listing": "career.match_listing",
    "refresh_source": "career.refresh_source",
})


def describe(capability):
    return {
        "name": capability.name,
        "agent": capability.agent,
        "version": capability.version,
        "action": capability.action.value,
        "classification": capability.data_class.value,
        "guest_allowed": capability.guest_allowed,
        "retry_safe": capability.retry_safe,
        "authority": "owner_backend",
    }


def catalog():
    return [
        describe(CAPABILITIES[name])
        for name in sorted(CAPABILITIES)
    ]


def plan(workflow_type, capability_name, version):
    if (
        type(workflow_type) is not str
        or type(capability_name) is not str
        or type(version) is not int
    ):
        raise ValueError("Invalid workflow definition")

    expected = WORKFLOW_TOOLS.get(workflow_type)

    if expected is None or expected != capability_name:
        raise ValueError("Workflow capability mismatch")

    capability = resolve_capability(expected)

    if capability.version != version:
        raise ValueError("Unsupported capability version")

    return {
        "plan_version": 1,
        "workflow_type": workflow_type,
        "steps": [{
            "position": 1,
            "tool": describe(capability),
            "requires_live_authorization": True,
            "executor": "owner_backend",
        }],
        "authorization_granted": False,
        "external_action_granted": False,
        "automatic_retry_granted": False,
    }
