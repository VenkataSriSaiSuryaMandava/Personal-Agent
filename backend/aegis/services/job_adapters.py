"""Normalize untrusted public job-board responses.

No network requests, HTML rendering or application execution
are performed by this module.
"""

import json
import re
import unicodedata

from datetime import datetime
from email.utils import parsedate_to_datetime
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from aegis.schemas.discovery import (
    JobSourceInput,
    JobListing,
    MAX_LISTINGS_PER_SOURCE,
    MAX_RESPONSE_BYTES,
)


class SourceResponseRejected(ValueError):
    pass


class BoardLimitExceeded(SourceResponseRejected):
    pass


ALLOWED_LINK_HOSTS = {
    "greenhouse": frozenset({
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
        "boards.eu.greenhouse.io",
        "job-boards.eu.greenhouse.io",
    }),
    "lever": frozenset({
        "jobs.lever.co",
        "jobs.eu.lever.co",
    }),
    "ashby": frozenset({
        "jobs.ashbyhq.com",
    }),
    "smartrecruiters": frozenset({
        "jobs.smartrecruiters.com",
    }),
    "workable": frozenset({
        "apply.workable.com",
        "jobs.workable.com",
    }),
    "recruitee": frozenset(),
    "jobicy": frozenset({"jobicy.com"}),
    "remoteok": frozenset({"remoteok.com"}),
    "wwr": frozenset({"weworkremotely.com"}),
}


def clean_text(value, limit, multiline=False):
    if not isinstance(value, str):
        return ""

    value.encode("utf-8", errors="strict")

    result = "".join(
        character
        for character in value
        if (
            unicodedata.category(character)
            not in {"Cc", "Cf"}
            or character in "\n\r\t"
        )
    )

    if multiline:
        result = "\n".join(
            " ".join(line.split())
            for line in result.splitlines()
        )
    else:
        result = " ".join(result.split())

    return result.strip()[:limit]


class PlainTextParser(HTMLParser):
    BLOCKS = {
        "p", "div", "br", "li", "ul", "ol",
        "h1", "h2", "h3", "h4", "h5",
        "section", "tr",
    }

    SUPPRESSED = {
        "script", "style", "iframe",
        "object", "svg", "template",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.suppressed = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SUPPRESSED:
            self.suppressed.append(tag)

        if not self.suppressed and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.suppressed:
            if self.suppressed[-1] == tag:
                self.suppressed.pop()
            return

        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


def html_to_text(value):
    if not isinstance(value, str):
        return ""

    parser = PlainTextParser()
    parser.feed(value)
    parser.close()

    return clean_text(
        "".join(parser.parts),
        30000,
        multiline=True,
    )


def safe_link(
    value, provider, board=None, external_id=None,
):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 2000
        or "\\" in value
        or any(
            char.isspace()
            or unicodedata.category(char) in {"Cc", "Cf"}
            for char in value
        )
    ):
        return ""

    try:
        url = urlsplit(value)

        if (
            url.scheme != "https"
            or url.username is not None
            or url.password is not None
            or url.port is not None
            or not url.path.startswith("/")
            or url.path.startswith("//")
        ):
            return ""

        if (
            provider == "greenhouse"
            and board == "stripe"
            and url.netloc.lower() == "stripe.com"
            and isinstance(external_id, str)
            and re.fullmatch(r"[0-9]{1,20}", external_id)
            and url.path == "/jobs/search"
            and url.query == "gh_jid=" + external_id
            and not url.fragment
        ):
            return (
                "https://stripe.com/jobs/search?gh_jid="
                + external_id
            )

        if (
            provider == "recruitee"
            and isinstance(board, str)
            and re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                board,
                flags=re.ASCII,
            )
            and url.netloc.lower() == board + ".recruitee.com"
            and url.path.startswith("/o/")
            and not url.fragment
        ):
            return value

        if provider in {"remoteok", "wwr"}:
            hosts = {
                "remoteok": "remoteok.com",
                "wwr": "weworkremotely.com",
            }

            host = hosts[provider]

            if (
                url.netloc.lower() == host
                and re.fullmatch(
                    r"/remote-jobs/[A-Za-z0-9-]{1,500}/?",
                    url.path,
                    flags=re.ASCII,
                )
                and not url.fragment
                and not url.query
            ):
                return "https://" + host + url.path

            return ""

        if provider == "jobicy":
            if (
                url.netloc.lower() == "jobicy.com"
                and re.fullmatch(
                    r"/jobs/[A-Za-z0-9-]{1,300}/?",
                    url.path,
                    flags=re.ASCII,
                )
                and not url.fragment
            ):
                return "https://jobicy.com" + url.path

            return ""

        if url.netloc.lower() in ALLOWED_LINK_HOSTS[provider]:
            return value

        # Databricks uses an employer-hosted Greenhouse
        # posting URL. Bind the URL to the listing identifier.
        if (
            provider == "greenhouse"
            and board == "databricks"
            and url.netloc.lower() == "databricks.com"
            and isinstance(external_id, str)
            and re.fullmatch(r"[0-9]{1,20}", external_id)
            and url.path == "/company/careers/open-positions/job"
            and url.query == "gh_jid=" + external_id
            and not url.fragment
        ):
            return (
                "https://databricks.com"
                "/company/careers/open-positions/job"
                "?gh_jid=" + external_id
            )

        # Explicit employer-specific browser link exception.
        # This never authorizes backend network requests.
        if (
            provider == "greenhouse"
            and board == "stripe"
            and url.netloc.lower() == "stripe.com"
            and isinstance(external_id, str)
            and re.fullmatch(r"[0-9]{1,20}", external_id)
            and not url.fragment
            and re.fullmatch(
                r"/careers/listing/[A-Za-z0-9-]+/"
                + external_id + r"/?",
                url.path,
            )
        ):
            # Strip tracking parameters from custom employer links.
            return "https://stripe.com" + url.path

    except (ValueError, KeyError):
        return ""

    return ""


def timestamp(value):
    if not isinstance(value, str):
        return None

    try:
        date = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if date.tzinfo is None:
            return None

        result = int(date.timestamp())

        if 0 <= result <= 253402300799:
            return result

    except (ValueError, OverflowError, OSError):
        pass

    return None


def milliseconds(value):
    if (
        type(value) is int
        and 0 <= value <= 253402300799999
    ):
        return value // 1000

    return None


def work_mode(value):
    if not isinstance(value, str):
        return "unknown"

    return {
        "remote": "remote",
        "hybrid": "hybrid",
        "onsite": "onsite",
        "on-site": "onsite",
    }.get(
        value.strip().lower(),
        "unknown",
    )


def identifier(value):
    if type(value) is int:
        value = str(value)

    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 200
        or any(
            char.isspace()
            or unicodedata.category(char) in {"Cc", "Cf"}
            for char in value
        )
    ):
        raise SourceResponseRejected(
            "Invalid listing identifier"
        )

    value.encode("utf-8", errors="strict")
    return value


def object_value(value):
    return value if isinstance(value, dict) else {}


def greenhouse_description(value):
    if not isinstance(value, str):
        return ""

    # Decode bounded layers of provider-escaped markup.
    # The result still passes through the plain-text parser.
    for _ in range(2):
        if "<" in value:
            break

        decoded = unescape(value)

        if decoded == value:
            break

        value = decoded

    return html_to_text(value)


def normalize_greenhouse(item, board=None):
    location = object_value(item.get("location"))

    departments = item.get("departments")

    department = ""

    if isinstance(departments, list):
        department = ", ".join(
            clean_text(entry.get("name"), 160)
            for entry in departments
            if isinstance(entry, dict)
        )

    external_id = identifier(item.get("id"))

    url = safe_link(
        item.get("absolute_url"),
        "greenhouse",
        board,
        external_id,
    )

    return JobListing(
        external_id=external_id,
        title=clean_text(item.get("title"), 160),
        location=clean_text(location.get("name"), 500),
        department=clean_text(department, 300),
        description=greenhouse_description(item.get("content")),
        posting_url=url,
        apply_url=url,
        published_at=timestamp(
            item.get("first_published")
        ),
    )


def normalize_lever(item):
    categories = object_value(item.get("categories"))

    description = item.get("descriptionPlain")

    if not isinstance(description, str):
        description = html_to_text(
            item.get("description")
        )

    sections = [description]

    lists = item.get("lists")

    if isinstance(lists, list):
        for section in lists:
            if isinstance(section, dict):
                sections.append(
                    clean_text(section.get("text"), 500)
                )
                sections.append(
                    html_to_text(section.get("content"))
                )

    sections.append(
        clean_text(
            item.get("additionalPlain"),
            30000,
            multiline=True,
        )
        or html_to_text(item.get("additional"))
    )

    return JobListing(
        external_id=identifier(item.get("id")),
        title=clean_text(item.get("text"), 160),
        location=clean_text(
            categories.get("location"), 500,
        ),
        department=clean_text(
            categories.get("team")
            or categories.get("department"),
            300,
        ),
        employment_type=clean_text(
            categories.get("commitment"), 100,
        ),
        description=clean_text(
            "\n".join(sections),
            30000,
            multiline=True,
        ),
        work_mode=work_mode(
            item.get("workplaceType")
        ),
        posting_url=safe_link(
            item.get("hostedUrl"), "lever",
        ),
        apply_url=safe_link(
            item.get("applyUrl"), "lever",
        ),
        published_at=milliseconds(
            item.get("createdAt")
        ),
    )


def normalize_ashby(item):
    description = item.get("descriptionPlain")

    if not isinstance(description, str):
        description = html_to_text(
            item.get("descriptionHtml")
        )

    mode = work_mode(item.get("workplaceType"))

    url = safe_link(
        item.get("jobUrl"), "ashby",
    )

    # Ashby's public response may not expose a separate ID.
    # Use the final job URL path component in that case.
    external_id = item.get("id")

    if external_id is None and url:
        external_id = urlsplit(url).path.rstrip(
            "/"
        ).rsplit("/", 1)[-1]

    return JobListing(
        external_id=identifier(external_id),
        title=clean_text(item.get("title"), 160),
        location=clean_text(item.get("location"), 500),
        department=clean_text(
            item.get("department")
            or item.get("team"),
            300,
        ),
        description=clean_text(
            description, 30000,
            multiline=True,
        ),
        employment_type=clean_text(
            item.get("employmentType"), 100,
        ),
        work_mode=mode,
        posting_url=url,
        apply_url=safe_link(
            item.get("applyUrl"), "ashby",
        ),
        published_at=timestamp(
            item.get("publishedAt")
        ),
    )


def normalize_smartrecruiters(item, board):
    external_id = identifier(item.get("id"))

    if not re.fullmatch(
        r"[A-Za-z0-9-]{1,200}", external_id
    ):
        raise SourceResponseRejected(
            "Invalid SmartRecruiters identifier"
        )

    location = object_value(item.get("location"))
    department = object_value(item.get("department"))
    employment = object_value(item.get("typeOfEmployment"))

    place = ", ".join(
        clean_text(location.get(key), 160)
        for key in ("city", "region", "country")
        if clean_text(location.get(key), 160)
    )

    posting_url = (
        "https://jobs.smartrecruiters.com/"
        + board + "/" + external_id
    )

    return JobListing(
        external_id=external_id,
        title=clean_text(item.get("name"), 160),
        location=(
            clean_text(location.get("fullLocation"), 500)
            or clean_text(place, 500)
        ),
        department=clean_text(
            department.get("label"), 300
        ),
        employment_type=clean_text(
            employment.get("label"), 100
        ),
        work_mode=(
            "remote"
            if location.get("remote") is True
            and location.get("hybrid") is not True
            else (
                "hybrid"
                if location.get("hybrid") is True
                else "unknown"
            )
        ),
        posting_url=safe_link(
            posting_url, "smartrecruiters"
        ),
        published_at=timestamp(
            item.get("releasedDate")
        ),
    )


def normalize_workable(item):
    external_id = identifier(
        item.get("shortcode")
    )

    location = object_value(item.get("location"))

    if isinstance(item.get("location"), str):
        place = clean_text(item["location"], 500)
    else:
        place = ", ".join(
            clean_text(location.get(key), 160)
            for key in ("city", "region", "country")
            if clean_text(location.get(key), 160)
        )

    if not place:
        place = ", ".join(
            clean_text(item.get(key), 160)
            for key in ("city", "state", "country")
            if clean_text(item.get(key), 160)
        )

    department = item.get("department")

    if isinstance(department, list):
        department = ", ".join(
            clean_text(value, 160)
            for value in department
            if isinstance(value, str)
        )

    return JobListing(
        external_id=external_id,
        title=clean_text(item.get("title"), 160),
        location=clean_text(place, 500),
        department=clean_text(department, 300),
        description=html_to_text(
            item.get("description")
        ),
        employment_type=clean_text(
            item.get("employment_type"), 100
        ),
        work_mode=(
            "remote" if item.get("telecommuting") is True
            else work_mode(item.get("workplace_type"))
        ),
        posting_url=safe_link(
            item.get("url"), "workable"
        ),
        apply_url=safe_link(
            item.get("application_url"), "workable"
        ),
        published_at=timestamp(
            item.get("published_at")
        ),
    )


def normalize_recruitee(item, board):
    external_id = identifier(item.get("id"))

    return JobListing(
        external_id=external_id,
        title=clean_text(item.get("title"), 160),
        location=clean_text(item.get("location"), 500),
        department=clean_text(
            item.get("department"), 300
        ),
        description=clean_text(
            html_to_text(item.get("description"))
            + "\n"
            + html_to_text(item.get("requirements")),
            30000,
            multiline=True,
        ),
        employment_type=clean_text(
            item.get("employment_type"), 100
        ),
        work_mode=work_mode(
            item.get("workplace_type")
        ),
        posting_url=safe_link(
            item.get("careers_url"),
            "recruitee",
            board,
            external_id,
        ),
        apply_url=safe_link(
            item.get("careers_apply_url"),
            "recruitee",
            board,
            external_id,
        ),
        published_at=timestamp(
            item.get("published_at")
        ),
    )


def provider_text_list(value, limit):
    if isinstance(value, str):
        return clean_text(value, limit)

    if isinstance(value, list):
        return clean_text(
            ", ".join(
                item for item in value
                if isinstance(item, str)
            ),
            limit,
        )

    return ""


def normalize_jobicy(item):
    external_id = identifier(item.get("id"))

    if not re.fullmatch(r"[0-9]{1,30}", external_id):
        raise SourceResponseRejected(
            "Invalid Jobicy listing identifier"
        )

    employer = clean_text(
        item.get("companyName"), 160
    )

    if not employer:
        raise SourceResponseRejected(
            "Missing marketplace employer"
        )

    description = html_to_text(
        item.get("jobDescription")
    )

    if not description:
        description = clean_text(
            item.get("jobExcerpt"), 30000,
            multiline=True,
        )

    location = provider_text_list(
        item.get("jobGeo"), 500
    )

    return JobListing(
        external_id=external_id,
        title=clean_text(
            item.get("jobTitle"), 160
        ),
        employer_name=employer,
        location=location,
        department=provider_text_list(
            item.get("jobIndustry"), 300
        ),
        employment_type=provider_text_list(
            item.get("jobType"), 100
        ),
        description=description,
        work_mode="remote",
        posting_url=safe_link(
            item.get("url"), "jobicy"
        ),
        published_at=timestamp(
            item.get("pubDate")
        ),
    )


def normalize_remoteok(item):
    external_id = identifier(item.get("id"))

    if not re.fullmatch(r"[0-9]{1,30}", external_id):
        raise SourceResponseRejected(
            "Invalid Remote OK identifier"
        )

    employer = clean_text(item.get("company"), 160)

    if not employer:
        raise SourceResponseRejected(
            "Missing marketplace employer"
        )

    posting = safe_link(
        item.get("url"), "remoteok"
    )

    if not posting or not re.search(
        r"-" + external_id + r"/?$",
        urlsplit(posting).path,
    ):
        raise SourceResponseRejected(
            "Remote OK listing URL mismatch"
        )

    published = timestamp(item.get("date"))

    if published is None:
        epoch = item.get("epoch")

        if type(epoch) is int and 0 <= epoch <= 253402300799:
            published = epoch

    return JobListing(
        external_id=external_id,
        title=clean_text(item.get("position"), 160),
        employer_name=employer,
        location=clean_text(item.get("location"), 500),
        department=provider_text_list(
            item.get("tags"), 300
        ),
        description=html_to_text(
            item.get("description")
        ),
        work_mode="remote",
        posting_url=posting,
        published_at=published,
    )


def rss_timestamp(value):
    try:
        date = parsedate_to_datetime(value)

        if date.tzinfo is None:
            return None

        result = int(date.timestamp())

        if 0 <= result <= 253402300799:
            return result

    except (ValueError, TypeError, OverflowError, OSError):
        pass

    return None


def normalize_wwr(raw):
    import hashlib

    try:
        root = ElementTree.fromstring(
            raw,
            forbid_dtd=True,
            forbid_entities=True,
            forbid_external=True,
        )

        if root.tag != "rss":
            raise SourceResponseRejected(
                "Invalid RSS root"
            )

        channels = root.findall("channel")

        if len(channels) != 1:
            raise SourceResponseRejected(
                "Invalid RSS channel"
            )

        items = channels[0].findall("item")

        if len(items) > MAX_LISTINGS_PER_SOURCE:
            raise BoardLimitExceeded()

        listings = {}

        for item in items:
            posting = safe_link(
                item.findtext("link", ""), "wwr"
            )

            if not posting:
                raise SourceResponseRejected(
                    "Invalid WWR posting URL"
                )

            heading = clean_text(
                item.findtext("title", ""), 400
            )

            # WWR publishes titles as employer: job title.
            # Reject ambiguous entries rather than fabricate
            # an employer identity.
            employer, separator, title = heading.partition(": ")

            employer = clean_text(employer, 160)
            title = clean_text(title, 160)

            if not separator or not employer or not title:
                raise SourceResponseRejected(
                    "Missing WWR employer or title"
                )

            # Stable identifier derived from the source URL.
            external_id = hashlib.sha256(
                posting.rstrip("/").encode("utf-8")
            ).hexdigest()

            location = ", ".join(dict.fromkeys(
                value for value in (
                    clean_text(item.findtext(key, ""), 160)
                    for key in ("region", "country", "state")
                )
                if value
            ))

            job = JobListing(
                external_id=external_id,
                title=title,
                employer_name=employer,
                location=clean_text(location, 500),
                department=clean_text(
                    item.findtext("category", ""), 300
                ),
                employment_type=clean_text(
                    item.findtext("type", ""), 100
                ),
                description=html_to_text(
                    item.findtext("description", "")
                ),
                work_mode="remote",
                posting_url=posting,
                published_at=rss_timestamp(
                    item.findtext("pubDate", "")
                ),
            )

            if external_id in listings:
                raise SourceResponseRejected(
                    "Duplicate WWR listing"
                )

            listings[external_id] = job

        return list(listings.values())

    except BoardLimitExceeded:
        raise

    except (
        DefusedXmlException,
        ParseError,
        ValueError,
        TypeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        raise SourceResponseRejected(
            "WWR response rejected"
        ) from None


def unique_object(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise SourceResponseRejected(
                "Duplicate JSON key"
            )

        result[key] = value

    return result


def reject_constant(value):
    raise SourceResponseRejected(
        "Invalid JSON constant"
    )


def normalize_response(source, raw):
    source = JobSourceInput.model_validate(
        source.model_dump()
    )

    if (
        not isinstance(raw, bytes)
        or not 1 <= len(raw) <= MAX_RESPONSE_BYTES
    ):
        raise SourceResponseRejected(
            "Invalid response size"
        )

    if source.provider == "wwr":
        return normalize_wwr(raw)

    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )

        if source.provider == "lever":
            rows = payload
            normalize = normalize_lever

        elif source.provider == "greenhouse":
            rows = object_value(payload).get("jobs")
            normalize = lambda item: normalize_greenhouse(item, source.board)

        elif source.provider == "ashby":
            rows = object_value(payload).get("jobs")
            normalize = normalize_ashby

        elif source.provider == "smartrecruiters":
            rows = object_value(payload).get("content")
            total = object_value(payload).get("totalFound")

            if type(total) is not int or total < 0:
                raise SourceResponseRejected(
                    "Invalid SmartRecruiters total"
                )

            if total > MAX_LISTINGS_PER_SOURCE:
                raise BoardLimitExceeded()

            if (
                not isinstance(rows, list)
                or len(rows) != total
                or type(payload.get("offset")) is not int
                or payload["offset"] != 0
            ):
                raise SourceResponseRejected(
                    "Incomplete SmartRecruiters snapshot"
                )

            normalize = lambda item: normalize_smartrecruiters(
                item, source.board
            )

        elif source.provider == "remoteok":
            if (
                not isinstance(payload, list)
                or not payload
                or not isinstance(payload[0], dict)
                or not isinstance(payload[0].get("legal"), str)
                or "id" in payload[0]
            ):
                raise SourceResponseRejected(
                    "Invalid Remote OK feed metadata"
                )

            rows = payload[1:]
            normalize = normalize_remoteok

        elif source.provider == "jobicy":
            if (
                not isinstance(payload, dict)
                or payload.get("success") is not True
                or type(payload.get("statusCode")) is not int
                or payload["statusCode"] != 200
            ):
                raise SourceResponseRejected(
                    "Invalid Jobicy response"
                )

            rows = payload.get("jobs")
            count = payload.get("jobCount")

            if (
                not isinstance(rows, list)
                or type(count) is not int
                or count != len(rows)
                or count > 100
            ):
                raise SourceResponseRejected(
                    "Invalid Jobicy listing count"
                )

            normalize = normalize_jobicy

        elif source.provider == "workable":
            rows = object_value(payload).get("jobs")
            normalize = normalize_workable

        elif source.provider == "recruitee":
            rows = object_value(payload).get("offers")
            normalize = lambda item: normalize_recruitee(
                item, source.board
            )

        else:
            raise SourceResponseRejected(
                "Unsupported provider"
            )

        if not isinstance(rows, list):
            raise SourceResponseRejected(
                "Invalid provider response"
            )

        if source.provider == "greenhouse":
            meta = object_value(payload.get("meta"))

            if "meta" in payload:
                total = meta.get("total")

                if type(total) is not int or total != len(rows):
                    raise SourceResponseRejected(
                        "Incomplete Greenhouse snapshot"
                    )

        if len(rows) > MAX_LISTINGS_PER_SOURCE:
            raise BoardLimitExceeded(
                "Board exceeds listing limit"
            )

        listings = {}

        for item in rows:
            if not isinstance(item, dict):
                raise SourceResponseRejected(
                    "Invalid listing"
                )

            if (
                source.provider == "ashby"
                and item.get("isListed") is False
            ):
                continue

            listing = normalize(item)

            previous = listings.get(
                listing.external_id
            )

            if previous is not None and previous != listing:
                raise SourceResponseRejected(
                    "Conflicting duplicate listing"
                )

            if (
                source.provider in {
                    "smartrecruiters", "remoteok", "jobicy",
                }
                and previous is not None
            ):
                raise SourceResponseRejected(
                    "Duplicate paginated listing"
                )

            listings[listing.external_id] = listing

        return list(listings.values())

    except BoardLimitExceeded:
        raise

    except (
        ValueError,
        TypeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        raise SourceResponseRejected(
            "Provider response rejected"
        ) from None
