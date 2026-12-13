"""Deterministic task validation.

The worker cannot persist records, grant permission,
execute workflows or access external services.
"""

from aegis.schemas.workspaces import (
    STATUSES,
    WorkspaceRecord,
    validate_record,
)


MAX_REVISION = 9007199254740991


def describe():
    return {
        "version": 1,
        "statuses": list(STATUSES["tasks"]),
        "priorities": ["low", "normal", "high"],
        "persistence_authority": "owner_backend",
        "execution_authorized": False,
    }


def prepare(operation, record, revision=None):
    if operation not in {"create", "update"}:
        raise ValueError("Unsupported task operation")

    if operation == "create":
        if revision is not None:
            raise ValueError("Unexpected revision")

    elif (
        type(revision) is not int
        or not 1 <= revision < MAX_REVISION
    ):
        raise ValueError("Invalid task revision")

    if type(record) is not dict:
        raise ValueError("Invalid task record")

    validated = validate_record(
        "tasks",
        WorkspaceRecord.model_validate(record),
    )

    return {
        "version": 1,
        "operation": operation,
        "record": validated.model_dump(mode="json"),
        "expected_revision": revision,
        "persistence_authority": "owner_backend",
        "execution_authorized": False,
    }
