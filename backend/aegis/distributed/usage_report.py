"""Read-only reporting for the independent inference ledger.

Reports local reservations and provider-reported token counts.
Does not query provider billing, retry requests, release quota
or modify uncertain outcomes.
"""

import argparse
import json
import sqlite3
import time

from contextlib import closing
from pathlib import Path

from aegis.security.rate_limit import UsageStorageUnavailable


LEDGER_PATH = Path("/rpc-state/replay.sqlite3")

STATUSES = (
    "pending",
    "completed",
    "denied",
    "uncertain",
    "quota_declined",
)

TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "total_tokens",
)


def summarize(path=LEDGER_PATH, *, days=7, now=None):
    if type(days) is not int or not 1 <= days <= 30:
        raise ValueError("Invalid reporting period")

    now = int(time.time()) if now is None else now

    if type(now) is not int or now < 0:
        raise ValueError("Invalid reporting timestamp")

    path = Path(path)

    if not path.is_file():
        raise UsageStorageUnavailable("Usage ledger unavailable")

    start = now - days * 86400

    counts = {
        status: 0 for status in STATUSES
    }

    tokens = {
        field: {
            "known_total": 0,
            "known_requests": 0,
            "unknown_requests": 0,
        }
        for field in TOKEN_FIELDS
    }

    models = {}
    providers = {}
    upstreams = {}

    try:
        with closing(sqlite3.connect(
            path.absolute().as_uri() + "?mode=ro",
            uri=True,
            timeout=2,
        )) as db:

            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")

            has_routes = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dispatch_routes'"
            ).fetchone()
            if has_routes:
                rows = db.execute("""
                    SELECT r.provider, r.upstream,
                           d.model, d.status,
                           d.input_tokens, d.output_tokens,
                           d.total_tokens
                    FROM dispatch_usage AS d
                    LEFT JOIN dispatch_routes AS r
                        ON r.nonce = d.nonce
                    WHERE d.created_at > ?
                      AND d.created_at <= ?
                """, (start, now))
            else:
                rows = db.execute("""
                    SELECT NULL AS provider,
                           NULL AS upstream,
                           model, status,
                           input_tokens, output_tokens,
                           total_tokens
                    FROM dispatch_usage
                    WHERE created_at > ?
                      AND created_at <= ?
                """, (start, now))

            for row in rows:
                status = row["status"]
                model = row["model"]

                if status not in counts:
                    raise UsageStorageUnavailable(
                        "Invalid ledger status"
                    )

                if type(model) is not str or not model:
                    raise UsageStorageUnavailable(
                        "Invalid ledger model"
                    )

                counts[status] += 1
                for breakdown, identifier in ((providers, row["provider"]), (upstreams, row["upstream"])):
                    bucket = breakdown.setdefault(identifier or "unattributed", {
                        "outcomes": dict.fromkeys(STATUSES, 0),
                        "reported_tokens": {field: {"known_total": 0, "unknown_requests": 0}
                                            for field in TOKEN_FIELDS},
                    })
                    bucket["outcomes"][status] += 1
                    for field in TOKEN_FIELDS:
                        value = row[field]
                        if value is None:
                            bucket["reported_tokens"][field]["unknown_requests"] += 1
                        elif type(value) is int and value >= 0:
                            bucket["reported_tokens"][field]["known_total"] += value

                if model not in models:
                    models[model] = {
                        name: 0 for name in STATUSES
                    }

                models[model][status] += 1

                for field in TOKEN_FIELDS:
                    value = row[field]

                    if value is None:
                        tokens[field]["unknown_requests"] += 1

                    elif type(value) is int and value >= 0:
                        tokens[field]["known_total"] += value
                        tokens[field]["known_requests"] += 1

                    else:
                        raise UsageStorageUnavailable(
                            "Invalid ledger token count"
                        )

            minute = db.execute("""
                SELECT COUNT(*)
                FROM api_usage
                WHERE provider = 'gemini'
                  AND created_at > ?
            """, (now - 60,)).fetchone()[0]

            daily = db.execute("""
                SELECT COUNT(*)
                FROM api_usage
                WHERE provider = 'gemini'
                  AND created_at > ?
            """, (now - 86400,)).fetchone()[0]

    except (sqlite3.Error, OSError):
        raise UsageStorageUnavailable(
            "Usage ledger unavailable"
        ) from None

    return {
        "scope": "independent_gateway_only",
        "window_days": days,
        "window_start": start,
        "window_end": now,
        "reservations": sum(counts.values()),
        "outcomes": counts,
        "reported_tokens": tokens,
        "models": models,
        "providers": providers,
        "upstreams": upstreams,
        "quota": {
            "minute_reserved": minute,
            "minute_limit": 3,
            "minute_remaining": max(0, 3 - minute),
            "daily_reserved": daily,
            "daily_limit": 30,
            "daily_remaining": max(0, 30 - daily),
        },
        "billing": {
            "verified": False,
            "actual_cost": None,
            "currency": None,
        },
        "coverage": {
            "legacy_backend_usage_included": False,
            "provider_billing_included": False,
            "maximum_ledger_retention_days": 30,
        },
        "read_only": True,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Read-only inference gateway usage report",
    )

    parser.add_argument(
        "--days",
        type=int,
        default=7,
        choices=range(1, 31),
    )

    args = parser.parse_args()

    try:
        result = summarize(days=args.days)

    except UsageStorageUnavailable:
        raise SystemExit("Usage ledger unavailable") from None

    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
