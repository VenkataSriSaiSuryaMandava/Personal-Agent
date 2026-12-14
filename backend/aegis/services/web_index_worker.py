"""Fixed-host HTTPS retrieval for public archive metadata."""

import http.client
import ssl
import sys

from aegis.services.web_source_index import (
    HOST,
    MAX_BYTES,
    validate_route,
)
from aegis.services.public_job_page import (
    resolve_public_addresses,
    PinnedHTTPSConnection,
)


def main():
    connection = None

    try:
        raw = sys.stdin.buffer.read(1501)
        route = validate_route(raw.decode("ascii"))

        addresses = resolve_public_addresses(HOST)

        connection = PinnedHTTPSConnection(
            HOST,
            addresses[0],
        )

        connection.request(
            "GET",
            route,
            headers={
                "User-Agent": "AegisAI/0.5",
                "Accept": "application/json, application/x-ndjson",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )

        response = connection.getresponse()

        if response.status in (429, 503):
            return 29

        if response.status != 200:
            return 1

        if response.getheader(
            "Content-Encoding", "identity"
        ).lower().strip() != "identity":
            return 1

        content_type = response.getheader(
            "Content-Type", ""
        ).split(";")[0].lower().strip()

        if content_type not in {
            "application/json",
            "application/x-ndjson",
            "application/jsonlines",
            "text/plain",
        }:
            return 1

        body = response.read(MAX_BYTES + 1)

        if len(body) > MAX_BYTES:
            return 1

        sys.stdout.buffer.write(body)
        sys.stdout.buffer.flush()

        return 0

    except (
        OSError,
        ValueError,
        RuntimeError,
        ssl.SSLError,
        http.client.HTTPException,
    ):
        return 1

    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
