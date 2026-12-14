"""Generate bounded public job search queries.

Raw resumes, profile records, identifiers and contact details
must not enter the search transport.
"""

from aegis.services.resume_discovery import ROLE_TITLES
from aegis.services.job_matching import normalize


MAX_ROLES = 3
MAX_QUERIES = 12

ROLE_MAP = {
    normalize(title): title
    for title in ROLE_TITLES
}

CHANNELS = (
    "direct_employers",
    "startups",
    "job_platforms",
    "staffing",
)


def reviewed_roles(roles):
    if type(roles) is not list or len(roles) > 100:
        raise ValueError("Invalid role evidence")

    result = []

    for value in roles:
        if type(value) is not str or len(value) > 300:
            raise ValueError("Invalid role evidence")

        role = ROLE_MAP.get(normalize(value))

        if role is not None and role not in result:
            result.append(role)

        if len(result) >= MAX_ROLES:
            break

    return result


def build_queries(roles):
    selected = reviewed_roles(roles)

    queries = []

    for role in selected:
        patterns = (
            (
                "direct_employers",
                f'"{role}" jobs United States company careers',
            ),
            (
                "startups",
                f'"{role}" hiring startups YC United States',
            ),
            (
                "job_platforms",
                f'"{role}" jobs United States LinkedIn Indeed',
            ),
            (
                "staffing",
                f'"{role}" jobs US staffing recruiting firms',
            ),
        )

        for channel, query in patterns:
            queries.append({
                "role": role,
                "channel": channel,
                "query": query,
            })

    if len(queries) > MAX_QUERIES:
        raise ValueError("Search query budget exceeded")

    return {
        "roles": selected,
        "queries": queries,
        "query_count": len(queries),
        "geography": "United States",
        "private_resume_transmitted": False,
        "network_requests": 0,
    }


def validate_query(query):
    if type(query) is not str or len(query) > 300:
        raise ValueError("Invalid search query")

    allowed = {
        row["query"]
        for role in ROLE_MAP.values()
        for row in build_queries([role])["queries"]
    }

    if query not in allowed:
        raise ValueError("Search query outside reviewed scope")

    return query
