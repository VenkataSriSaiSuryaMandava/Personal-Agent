"""Reviewed Assistant MCP host with a shared deadline."""

import socket
import time

from aegis.distributed.assistant_mcp import (
    INITIALIZATION,
    TOOLS,
    call_tool,
    result_payload,
)
from aegis.distributed.assistant_protocol import (
    ADDRESS,
    encode,
)
from aegis.distributed.assistant_stream import (
    SESSION_DEADLINE,
    Stream,
)
from aegis.distributed.context_mcp import VERSION
from aegis.distributed.context_server import check_peer
from aegis.distributed.skills import reviewed_tool
from aegis.services.agents.permissions import CapabilityDenied


ALLOWED_SKILLS = frozenset({
    "assistant-planning",
    "assistant-catalog",
})


def invoke(skill, arguments, address=ADDRESS):
    try:
        from aegis.distributed.assistant_host import (
            distributed_enabled,
        )

        if not distributed_enabled():
            raise ValueError("Distributed Assistant required")

        if skill not in ALLOWED_SKILLS:
            raise ValueError("Unregistered skill")

        tool = reviewed_tool(skill)
        expected = call_tool(tool, arguments)

        deadline = time.monotonic() + SESSION_DEADLINE

        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(SESSION_DEADLINE)
            connection.connect(address)
            check_peer(connection)

            stream = Stream(
                connection,
                deadline=deadline,
            )

            def request(method, params, identifier=None):
                payload = {
                    "jsonrpc": "2.0",
                    "method": method,
                    "params": params,
                }

                if identifier is not None:
                    payload["id"] = identifier

                stream.send(payload)

                if identifier is None:
                    return None

                response = stream.receive()

                if (
                    type(response) is not dict
                    or set(response) != {
                        "jsonrpc", "id", "result",
                    }
                    or response["jsonrpc"] != "2.0"
                    or type(response["id"]) is not int
                    or response["id"] != identifier
                ):
                    raise ValueError("Invalid MCP response")

                return response["result"]

            initialization = request(
                "initialize",
                {
                    "protocolVersion": VERSION,
                    "capabilities": {},
                    "clientInfo": {
                        "name": "aegis-owner-backend",
                        "version": "1.0.0",
                    },
                },
                1,
            )

            if encode(initialization) != encode(INITIALIZATION):
                raise ValueError("Initialization mismatch")

            request("notifications/initialized", {})

            tools = request("tools/list", {}, 2)

            if encode(tools) != encode({"tools": TOOLS}):
                raise ValueError("Unreviewed catalog")

            result = request(
                "tools/call",
                {
                    "name": tool,
                    "arguments": arguments,
                },
                3,
            )

            if encode(result) != encode(
                result_payload(expected)
            ):
                raise ValueError("MCP result mismatch")

            stream.remaining()

            return expected

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        UnicodeError,
        RecursionError,
    ):
        raise CapabilityDenied(
            "Assistant MCP unavailable"
        ) from None
