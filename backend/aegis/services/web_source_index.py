"""Bounded Common Crawl index discovery.

Archived references are not verified active job postings.
No arbitrary network destination is accepted.
No resume, profile, credentials or search history is transmitted.
"""

import json
import re
import subprocess
import sys
import time

from threading import Lock
from urllib.parse import urlencode

from aegis.services.source_discovery import provider_board


HOST = "index.commoncrawl.org"

HOSTS = (
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "jobs.smartrecruiters.com",
)

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 5000
REQUEST_TIMEOUT = 20
MIN_INTERVAL = 30

LOCK = Lock()
LAST_REQUEST = None

COLLECTION_PATTERN = re.compile(
    r"CC-MAIN-[0-9]{4}-[0-9]{2}",
    re.ASCII,
)


class IndexUnavailable(RuntimeError):
    pass


class IndexCooldown(IndexUnavailable):
    pass


def unique_object(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate index field")

        result[key] = value

    return result


def decode_json(raw):
    return json.loads(
        raw,
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )


def reject_constant(value):
    raise ValueError("Invalid JSON constant")


def validate_route(route):
    if type(route) is not str or len(route) > 1500:
        raise ValueError("Invalid index route")

    if route == "/collinfo.json":
        return route

    match = re.fullmatch(
        r"/(CC-MAIN-[0-9]{4}-[0-9]{2})-index\?(.+)",
        route,
    )

    if not match:
        raise ValueError("Invalid index route")

    from urllib.parse import parse_qs

    fields = parse_qs(
        match[2],
        strict_parsing=True,
        max_num_fields=10,
    )

    if set(fields) != {
        "url", "output", "filter",
        "page", "pageSize", "limit",
    }:
        raise ValueError("Invalid index query")

    if any(len(values) != 1 for values in fields.values()):
        raise ValueError("Duplicate query fields")

    if (
        fields["url"][0] not in {
            host + "/*" for host in HOSTS
        }
        or fields["output"][0] != "json"
        or fields["filter"][0] != "status:200"
        or fields["pageSize"][0] != "1"
        or fields["limit"][0] != str(MAX_ROWS)
        or not re.fullmatch(
            r"[0-9]{1,5}", fields["page"][0],
        )
    ):
        raise ValueError("Invalid index parameters")

    return route


def fetch(route, check_permission):
    global LAST_REQUEST

    validate_route(route)
    check_permission()

    if not LOCK.acquire(blocking=False):
        raise IndexCooldown("Index request already active")

    try:
        now = time.monotonic()

        if (
            LAST_REQUEST is not None
            and now - LAST_REQUEST < MIN_INTERVAL
        ):
            raise IndexCooldown("Index cooldown active")

        check_permission()

        LAST_REQUEST = now

        try:
            outcome = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "aegis.services.web_index_worker",
                ],
                input=route.encode("ascii"),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=REQUEST_TIMEOUT,
                check=False,
                env={
                    "PYTHONIOENCODING": "utf-8",
                },
            )
        except (OSError, subprocess.TimeoutExpired):
            raise IndexUnavailable(
                "Web index unavailable"
            ) from None

        check_permission()

        if outcome.returncode == 29:
            raise IndexCooldown(
                "Index provider requested cooldown"
            )

        if (
            outcome.returncode != 0
            or len(outcome.stdout) > MAX_BYTES
        ):
            raise IndexUnavailable("Web index unavailable")

        return outcome.stdout

    finally:
        LOCK.release()


def latest_collection(check_permission):
    try:
        records = decode_json(
            fetch("/collinfo.json", check_permission)
        )

        if (
            type(records) is not list
            or not 1 <= len(records) <= 1000
        ):
            raise ValueError("Invalid index collections")

        candidates = []

        for record in records:
            if type(record) is not dict:
                continue

            identifier = record.get("id")

            if (
                type(identifier) is str
                and COLLECTION_PATTERN.fullmatch(identifier)
            ):
                candidates.append(identifier)

        if not candidates:
            raise ValueError("No valid index collections")

        return max(candidates)

    except (ValueError, TypeError, RecursionError):
        raise IndexUnavailable(
            "Invalid index collection response"
        ) from None


def index_route(collection, host, page):
    if (
        type(collection) is not str
        or not COLLECTION_PATTERN.fullmatch(collection)
        or host not in HOSTS
        or type(page) is not int
        or not 0 <= page <= 99999
    ):
        raise ValueError("Invalid index request")

    return validate_route(
        "/" + collection + "-index?" + urlencode({
            "url": host + "/*",
            "output": "json",
            "filter": "status:200",
            "page": page,
            "pageSize": 1,
            "limit": MAX_ROWS,
        })
    )


def parse_index(raw, host):
    if (
        type(raw) is not bytes
        or len(raw) > MAX_BYTES
        or host not in HOSTS
    ):
        raise ValueError("Invalid index response")

    from urllib.parse import urlsplit, urlunsplit

    references = []
    seen = set()
    rejected = 0
    rows = 0
    truncated = False

    for line in raw.splitlines():
        if not line.strip():
            continue

        if rows >= MAX_ROWS:
            truncated = True
            break

        rows += 1

        if len(line) > 16384:
            rejected += 1
            continue

        try:
            record = decode_json(line)

            if type(record) is not dict:
                raise ValueError("Invalid index record")

            if record.get("status") != "200":
                raise ValueError("Unsuccessful archived capture")

            value = record.get("url")

            if type(value) is not str or len(value) > 2000:
                raise ValueError("Invalid archived URL")

            parsed = urlsplit(value)

            if (
                parsed.scheme != "https"
                or parsed.hostname != host
                or parsed.netloc.lower() != host
            ):
                raise ValueError("Unexpected archived host")

            # Discard tracking parameters and fragments.
            # Never retain arbitrary query values.
            value = urlunsplit((
                "https",
                host,
                parsed.path,
                "",
                "",
            ))

            if provider_board(value) is None:
                raise ValueError("Unsupported source reference")

        except (
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
        ):
            rejected += 1
            continue

        if value not in seen:
            seen.add(value)
            references.append(value)

    return {
        "references": references,
        "archive_rows": rows,
        "rejected_rows": rejected,
        "truncated": truncated,
    }


def discover_page(
    collection,
    host,
    page,
    check_permission,
):
    route = index_route(collection, host, page)

    raw = fetch(route, check_permission)

    result = parse_index(raw, host)

    check_permission()

    return {
        **result,
        "collection": collection,
        "host": host,
        "page": page,
        "archive_only": True,
        "live_jobs_verified": 0,
        "coverage_complete": False,
        "next_page_candidate": page + 1 if page < 99999 else None,
    }
