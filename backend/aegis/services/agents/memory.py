"""Owner-selected local memory. No conversation injection, storage copies or cloud calls."""
import json
import os

from aegis.distributed.context_host import invoke
from aegis.distributed.context_mcp import assemble
from aegis.services.agents.permissions import authorize_local_capability, CapabilityDenied
from aegis.storage.database import connect
from aegis.storage.settings import load_settings
from aegis.storage.workspaces import serialize


def selected(user_id, parameters, path):
    if os.getenv("AEGIS_RUNTIME_MODE") != "private" or os.getenv("AEGIS_DEMO_MODE", "0") != "0":
        raise CapabilityDenied()
    authorize_local_capability("memory.context", scoped_grant=True,
                               emergency_stop=load_settings(path).settings.emergency_stop)
    with connect(path) as db:
        row = db.execute("""
            SELECT * FROM workspace_records
            WHERE user_id=? AND workspace='memory' AND id=? AND revision=?
        """, (user_id, str(parameters.memory_id), parameters.expected_revision)).fetchone()
    if row is None:
        raise LookupError()
    record = serialize(row)
    if record["status"] != "active":
        raise LookupError()
    return {key: record[key] for key in ("title", "detail", "notes") if record[key]}


def prepare(user_id, parameters, path):
    fields = selected(user_id, parameters, path)
    message = json.dumps(fields, separators=(",", ":"), ensure_ascii=False)
    if len(message) > 4000:
        raise ValueError("Selected memory exceeds context budget")
    arguments = {"message": message, "history": []}

    # Validate against the existing MCP transport contract
    # before opening the worker connection.
    expected = assemble(arguments)
    result = invoke("memory-context", arguments)

    if result != expected:
        raise RuntimeError("Memory context response mismatch")
    if selected(user_id, parameters, path) != fields:
        raise LookupError()
    return result


def metrics(user_id, parameters, path):
    result = prepare(user_id, parameters, path)
    return {"revision": parameters.expected_revision, "input_bytes": result["input_bytes"],
            "serialized_bytes": result["serialized_bytes"]}
