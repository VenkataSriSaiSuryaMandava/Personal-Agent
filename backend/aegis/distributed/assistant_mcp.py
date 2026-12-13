"""Restricted local MCP planning and discovery."""

from aegis.distributed.context_mcp import VERSION
from aegis.distributed.assistant_engine import (
    WORKFLOW_TOOLS,
    catalog,
    plan,
)
from aegis.distributed.assistant_protocol import encode


TOOLS = [
    {
        "name": "assistant.catalog",
        "description": (
            "Discover registered capability restrictions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "assistant.plan",
        "description": (
            "Prepare a deterministic workflow plan."
        ),
        "inputSchema": {
            "type": "object",
            "required": [
                "workflow_type",
                "capability",
                "version",
            ],
            "additionalProperties": False,
            "properties": {
                "workflow_type": {
                    "type": "string",
                    "enum": sorted(WORKFLOW_TOOLS),
                },
                "capability": {
                    "type": "string",
                    "enum": sorted(WORKFLOW_TOOLS.values()),
                },
                "version": {
                    "type": "integer",
                    "minimum": 1,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
]


INITIALIZATION = {
    "protocolVersion": VERSION,
    "capabilities": {"tools": {}},
    "serverInfo": {
        "name": "aegis-assistant",
        "version": "1.0.0",
    },
}


def result_payload(data):
    return {
        "content": [{
            "type": "text",
            "text": encode(data).decode("utf-8"),
        }],
        "structuredContent": data,
        "isError": False,
    }


def call_tool(name, arguments):
    if type(arguments) is not dict:
        raise ValueError("Invalid tool arguments")

    if name == "assistant.catalog":
        if arguments:
            raise ValueError("Unexpected catalog arguments")

        return {"tools": catalog()}

    if name == "assistant.plan":
        if set(arguments) != {
            "workflow_type",
            "capability",
            "version",
        }:
            raise ValueError("Invalid plan arguments")

        return plan(
            arguments["workflow_type"],
            arguments["capability"],
            arguments["version"],
        )

    raise ValueError("Unregistered tool")


class Session:
    def __init__(self):
        self.negotiated = False
        self.initialized = False
        self.called = False

    def process(self, payload):
        identifier = None

        try:
            if (
                type(payload) is not dict
                or payload.get("jsonrpc") != "2.0"
                or not set(payload) <= {
                    "jsonrpc", "id", "method", "params",
                }
                or type(payload.get("method")) is not str
            ):
                raise ValueError("Invalid message")

            identifier = payload.get("id")
            method = payload["method"]
            params = payload.get("params", {})

            if type(params) is not dict:
                raise ValueError("Invalid parameters")

            if "id" not in payload:
                if (
                    method == "notifications/initialized"
                    and self.negotiated
                    and not self.initialized
                    and not params
                ):
                    self.initialized = True

                return None

            if type(identifier) not in (int, str):
                raise ValueError("Invalid identifier")

            if method == "initialize":
                if (
                    self.negotiated
                    or params.get("protocolVersion") != VERSION
                    or type(params.get("capabilities")) is not dict
                    or type(params.get("clientInfo")) is not dict
                ):
                    raise ValueError("Invalid initialization")

                self.negotiated = True
                result = INITIALIZATION

            elif method == "ping" and not params:
                result = {}

            elif not self.initialized:
                raise ValueError("Initialization required")

            elif method == "tools/list" and not params:
                result = {"tools": TOOLS}

            elif (
                method == "tools/call"
                and not self.called
                and set(params) == {"name", "arguments"}
                and type(params["name"]) is str
            ):
                self.called = True

                result = result_payload(
                    call_tool(
                        params["name"],
                        params["arguments"],
                    )
                )

            else:
                raise ValueError("Unsupported operation")

            return {
                "jsonrpc": "2.0",
                "id": identifier,
                "result": result,
            }

        except (
            ValueError,
            TypeError,
            KeyError,
            UnicodeError,
            RecursionError,
        ):
            return {
                "jsonrpc": "2.0",
                "id": identifier
                if type(identifier) in (int, str)
                else None,
                "error": {
                    "code": -32602,
                    "message": "Invalid Assistant request",
                },
            }
