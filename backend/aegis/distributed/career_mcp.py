"""Restricted Career assessment MCP tools."""

from aegis.distributed.context_mcp import VERSION
from aegis.distributed.career_engine import assess, describe
from aegis.distributed.career_protocol import encode


ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "openWorldHint": False,
}

SHORT_TEXT = {"type": "string", "maxLength": 300}

TOOLS = [
    {
        "name": "career.catalog",
        "description": "Discover reviewed Career capabilities.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "annotations": ANNOTATIONS,
    },
    {
        "name": "career.match",
        "description": (
            "Assess local resume and listing compatibility. "
            "Does not establish hiring probability."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "profile", "job",
                "resume_text", "resume_only",
            ],
            "properties": {
                "profile": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "skills", "target_roles",
                        "target_locations", "work_mode",
                        "employment_type",
                    ],
                    "properties": {
                        "skills": {
                            "type": "array",
                            "maxItems": 100,
                            "items": SHORT_TEXT,
                        },
                        "target_roles": {
                            "type": "array",
                            "maxItems": 30,
                            "items": SHORT_TEXT,
                        },
                        "target_locations": {
                            "type": "array",
                            "maxItems": 30,
                            "items": SHORT_TEXT,
                        },
                        "work_mode": {
                            "enum": [
                                "any", "remote",
                                "hybrid", "onsite",
                            ],
                        },
                        "employment_type": {
                            "enum": [
                                "any", "full_time",
                                "part_time", "contract",
                                "internship",
                            ],
                        },
                    },
                },
                "job": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "title", "location",
                        "description",
                        "employment_type", "work_mode",
                    ],
                    "properties": {
                        "title": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 160,
                        },
                        "location": {
                            "type": "string",
                            "maxLength": 500,
                        },
                        "description": {
                            "type": "string",
                            "maxLength": 30000,
                        },
                        "employment_type": {
                            "type": "string",
                            "maxLength": 100,
                        },
                        "work_mode": {
                            "enum": [
                                "unknown", "remote",
                                "hybrid", "onsite",
                            ],
                        },
                    },
                },
                "resume_text": {
                    "type": "string",
                    "maxLength": 100000,
                },
                "resume_only": {
                    "type": "boolean",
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
        "name": "aegis-career",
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
        raise ValueError("Invalid Career arguments")

    if name == "career.catalog":
        if arguments:
            raise ValueError("Unexpected catalog arguments")
        return describe()

    if name == "career.match":
        if set(arguments) != {
            "profile", "job",
            "resume_text", "resume_only",
        }:
            raise ValueError("Invalid Career fields")

        return assess({
            "operation": "match",
            "version": 1,
            **arguments,
        })

    raise ValueError("Unregistered Career tool")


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
                    "message": "Invalid Career request",
                },
            }
