"""Reviewed local Research MCP capabilities."""

from aegis.distributed.context_mcp import VERSION
from aegis.distributed.research_protocol import encode, process
from aegis.distributed.research_engine import describe


ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "openWorldHint": False,
}

COUNT = {"type": "integer", "minimum": 0, "maximum": 1000000}

TIMESTAMP = {
    "type": ["integer", "null"],
    "minimum": 0,
    "maximum": 253402300799,
}

TOOLS = [
    {
        "name": "research.catalog",
        "description": "Discover reviewed Research capabilities.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "annotations": ANNOTATIONS,
    },
    {
        "name": "research.company_summary",
        "description": (
            "Summarize cached job-board aggregates. "
            "Does not independently verify company identity."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "source", "count", "modes",
                "departments", "now",
            ],
            "properties": {
                "source": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "id", "company", "provider", "board",
                        "last_success_at", "last_attempt_at",
                        "last_result",
                    ],
                    "properties": {
                        "id": {
                            "type": "string",
                            "minLength": 36,
                            "maxLength": 36,
                        },
                        "company": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 160,
                        },
                        "provider": {
                            "enum": [
                                "greenhouse", "lever",
                                "ashby", "smartrecruiters",
                            ],
                        },
                        "board": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 100,
                        },
                        "last_success_at": TIMESTAMP,
                        "last_attempt_at": TIMESTAMP,
                        "last_result": {
                            "type": ["string", "null"],
                            "maxLength": 500,
                        },
                    },
                },
                "count": COUNT,
                "modes": {
                    "type": "array",
                    "maxItems": 4,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["work_mode", "count"],
                        "properties": {
                            "work_mode": {
                                "enum": [
                                    "remote", "hybrid",
                                    "onsite", "unknown",
                                ],
                            },
                            "count": COUNT,
                        },
                    },
                },
                "departments": {
                    "type": "array",
                    "maxItems": 10,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["department", "count"],
                        "properties": {
                            "department": {
                                "type": "string",
                                "maxLength": 300,
                            },
                            "count": COUNT,
                        },
                    },
                },
                "now": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 253402300799,
                },
            },
        },
        "annotations": ANNOTATIONS,
    },
]


INITIALIZATION = {
    "protocolVersion": VERSION,
    "capabilities": {"tools": {}},
    "serverInfo": {
        "name": "aegis-research",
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
        raise ValueError("Invalid Research arguments")

    if name == "research.catalog":
        if arguments:
            raise ValueError("Unexpected catalog arguments")
        return describe()

    if name == "research.company_summary":
        if set(arguments) != {
            "source", "count", "modes",
            "departments", "now",
        }:
            raise ValueError("Invalid Research fields")

        return process({
            "operation": "company_summary",
            "version": 1,
            **arguments,
        })

    raise ValueError("Unregistered Research tool")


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
                    "message": "Invalid Research request",
                },
            }
