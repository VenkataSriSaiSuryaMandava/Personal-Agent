"""Bounded public job-board HTTPS transport."""

import http.client
import json
import ssl
import sys

from urllib.parse import urlsplit

from aegis.schemas.discovery import (
    JobSourceInput,
    MAX_RESPONSE_BYTES,
    MAX_LISTINGS_PER_SOURCE,
    REQUEST_TIMEOUT,
)

from aegis.services.job_sources import source_endpoint
from aegis.services.job_provider_registry import (
    enabled_transport_hosts,
)


class TransportRejected(Exception):
    pass


ALLOWED_HOSTS = enabled_transport_hosts()


def download_page(
    source, *, offset=0, byte_limit=None,
):
    if byte_limit is None:
        byte_limit = MAX_RESPONSE_BYTES

    if (
        type(byte_limit) is not int
        or not 1 <= byte_limit <= MAX_RESPONSE_BYTES
    ):
        raise TransportRejected()

    endpoint = urlsplit(
        source_endpoint(source, offset=offset)
    )

    if (
        endpoint.scheme != "https"
        or endpoint.netloc not in ALLOWED_HOSTS
        or endpoint.fragment
        or endpoint.port is not None
    ):
        raise TransportRejected()

    target = endpoint.path

    if endpoint.query:
        target += "?" + endpoint.query

    connection = http.client.HTTPSConnection(
        endpoint.hostname,
        port=443,
        timeout=REQUEST_TIMEOUT,
        context=ssl.create_default_context(),
    )

    try:
        connection.request(
            "GET",
            target,
            headers={
                "Accept": (
                    "application/rss+xml, application/xml, text/xml"
                    if source.provider == "wwr"
                    else "application/json"
                ),
                "Accept-Encoding": "identity",
                "User-Agent": "AegisAI/JobDiscovery",
                "Connection": "close",
            },
        )

        response = connection.getresponse()

        # Redirects are deliberately not followed.
        if response.status != 200:
            raise TransportRejected()

        content_types = response.headers.get_all(
            "Content-Type", [],
        )

        if len(content_types) != 1:
            raise TransportRejected()

        media = content_types[0].split(
            ";", 1,
        )[0].strip().lower()

        permitted_media = (
            {
                "application/rss+xml",
                "application/xml",
                "text/xml",
            }
            if source.provider == "wwr"
            else {"application/json"}
        )

        if media not in permitted_media:
            raise TransportRejected()

        encodings = response.headers.get_all(
            "Content-Encoding", [],
        )

        if encodings and encodings != ["identity"]:
            raise TransportRejected()

        lengths = response.headers.get_all(
            "Content-Length", [],
        )

        declared = None

        if lengths:
            if (
                len(lengths) != 1
                or not lengths[0].isascii()
                or not lengths[0].isdecimal()
                or len(lengths[0]) > 10
            ):
                raise TransportRejected()

            declared = int(lengths[0])

            if not 1 <= declared <= byte_limit:
                raise TransportRejected()

        transfers = response.headers.get_all(
            "Transfer-Encoding", [],
        )

        if transfers and (
            lengths
            or len(transfers) != 1
            or transfers[0].strip().lower() != "chunked"
        ):
            raise TransportRejected()

        body = bytearray()

        while True:
            remaining = byte_limit - len(body)

            chunk = response.read(
                min(65536, remaining + 1)
            )

            if not chunk:
                break

            body.extend(chunk)

            if len(body) > byte_limit:
                raise TransportRejected()

        if not body:
            raise TransportRejected()

        if declared is not None and len(body) != declared:
            raise TransportRejected()

        return bytes(body)

    finally:
        connection.close()


def collect_smartrecruiters(source):
    from aegis.services.job_adapters import (
        unique_object,
        reject_constant,
        identifier,
    )

    rows = []
    seen = set()
    expected_total = None
    remaining = MAX_RESPONSE_BYTES

    # One worker invocation and one overall parent timeout.
    # Never follow provider-supplied pagination URLs.
    for _ in range(10):
        offset = len(rows)

        raw = download_page(
            source,
            offset=offset,
            byte_limit=remaining,
        )

        remaining -= len(raw)

        page = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )

        if not isinstance(page, dict):
            raise TransportRejected()

        total = page.get("totalFound")
        reported_offset = page.get("offset")
        page_limit = page.get("limit")
        content = page.get("content")

        if (
            type(total) is not int
            or total < 0
            or type(reported_offset) is not int
            or reported_offset != offset
            or type(page_limit) is not int
            or not 1 <= page_limit <= 100
            or not isinstance(content, list)
        ):
            raise TransportRejected()

        if total > MAX_LISTINGS_PER_SOURCE:
            # Bounded metadata response lets the existing
            # normalizer classify the board as limited.
            return json.dumps({
                "offset": 0,
                "totalFound": total,
                "content": [],
            }).encode("utf-8")

        if expected_total is None:
            expected_total = total
        elif total != expected_total:
            raise TransportRejected()

        if (
            offset > total
            or len(content) != min(
                page_limit, total - offset
            )
        ):
            raise TransportRejected()

        for item in content:
            if not isinstance(item, dict):
                raise TransportRejected()

            key = identifier(item.get("id"))

            if key in seen:
                raise TransportRejected()

            seen.add(key)
            rows.append(item)

        if len(rows) == expected_total:
            result = json.dumps(
                {
                    "offset": 0,
                    "totalFound": expected_total,
                    "content": rows,
                },
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")

            if len(result) > MAX_RESPONSE_BYTES:
                raise TransportRejected()

            return result

    raise TransportRejected()


def download(source):
    if source.provider == "smartrecruiters":
        return collect_smartrecruiters(source)

    return download_page(source)


def main():
    try:
        raw = sys.stdin.buffer.read(4097)

        if not 1 <= len(raw) <= 4096:
            return 1

        payload = json.loads(raw)

        if (
            not isinstance(payload, dict)
            or set(payload) != {"provider", "board"}
        ):
            return 1

        source = JobSourceInput(
            provider=payload["provider"],
            board=payload["board"],
            company="Public employer",
        )

        result = download(source)

        sys.stdout.buffer.write(result)
        sys.stdout.buffer.flush()

        return 0

    except Exception:
        # Provider error bodies and network details are not exposed.
        return 1


if __name__ == "__main__":
    sys.exit(main())
