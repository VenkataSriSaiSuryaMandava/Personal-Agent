"""Bounded public HTTPS job-page retrieval."""

import http.client
import ipaddress
import json
import re
import socket
import ssl
import unicodedata

from html.parser import HTMLParser
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, urlsplit, urljoin


MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT = 10


class PageRejected(ValueError):
    """Unsafe or unsupported retrieval destination."""


class PageUnavailable(RuntimeError):
    """Public webpage could not be retrieved."""

    def __init__(self, message, *, reason="retrieval_failed"):
        super().__init__(message)
        self.reason = reason


def validate_url(value):
    if not isinstance(value, str):
        raise PageRejected("Invalid URL")

    if not 1 <= len(value) <= 2000:
        raise PageRejected("Invalid URL length")

    if any(
        c.isspace()
        or c == chr(92)
        or unicodedata.category(c) in {"Cc", "Cf"}
        for c in value
    ):
        raise PageRejected("Invalid URL characters")

    try:
        parsed = urlsplit(value)

        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.username is None
            and parsed.password is None
            and parsed.port is None
            and not parsed.fragment
            and parsed.netloc.lower() == parsed.hostname
        )
    except ValueError:
        raise PageRejected("Malformed URL") from None

    if not valid:
        raise PageRejected("Public HTTPS URL required")

    host = parsed.hostname

    if parsed.path.startswith("//") or host.endswith(".onion"):
        raise PageRejected("Unsafe destination")

    if not re.fullmatch(
        r"[a-z0-9.-]+", host
    ):
        raise PageRejected("Invalid hostname")

    labels = host.split(".")

    if len(labels) < 2 or any(
        not label
        or len(label) > 63
        or label.startswith("-")
        or label.endswith("-")
        for label in labels
    ):
        raise PageRejected("Invalid public hostname")

    if host.endswith((
        ".localhost", ".local", ".internal",
        ".lan", ".home", ".test", ".invalid",
    )):
        raise PageRejected("Private hostname")

    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise PageRejected("IP literals are not allowed")

    return parsed


def validate_address(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise PageRejected("Invalid network address") from None

    if (
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address.is_loopback
        or address.is_link_local
        or address.is_unspecified
    ):
        raise PageRejected("Non-public network destination")

    if address.version == 6 and (
        address.ipv4_mapped is not None
        or address.sixtofour is not None
        or address.teredo is not None
        or address in ipaddress.ip_network("64:ff9b::/96")
        or address in ipaddress.ip_network("64:ff9b:1::/48")
    ):
        raise PageRejected("Unsupported address translation")

    return str(address)


def resolve_public_addresses(host):
    try:
        records = socket.getaddrinfo(
            host, 443,
            type=socket.SOCK_STREAM,
        )
    except OSError:
        raise PageUnavailable("DNS lookup failed", reason="dns_failed") from None

    addresses = tuple(dict.fromkeys(
        validate_address(record[4][0])
        for record in records
    ))

    if not addresses or len(addresses) > 32:
        raise PageRejected("Invalid DNS response")

    return addresses


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a validated IP while verifying the hostname."""

    def __init__(self, host, address):
        super().__init__(
            host,
            port=443,
            timeout=TIMEOUT,
            context=ssl.create_default_context(),
        )
        self.address = validate_address(address)

    def connect(self):
        raw = socket.create_connection(
            (self.address, 443),
            timeout=self.timeout,
        )

        try:
            self.sock = self._context.wrap_socket(
                raw,
                server_hostname=self.host,
            )
        except BaseException:
            raw.close()
            raise


def fetch_public_page(url, *, check_permission):
    """Retrieve public HTML without cookies or credentials."""

    current = url

    for hop in range(MAX_REDIRECTS + 1):
        check_permission()

        parsed = validate_url(current)
        _check_robots(current, check_permission)
        addresses = resolve_public_addresses(parsed.hostname)

        check_permission()

        connection = PinnedHTTPSConnection(
            parsed.hostname, addresses[0]
        )

        try:
            route = parsed.path or "/"

            if parsed.query:
                route += "?" + parsed.query
            route = quote(route, safe="/%?&=+;:@!$'()*,-._~[]")

            connection.request(
                "GET",
                route,
                headers={
                    "User-Agent": "AegisAI/0.5",
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )

            response = connection.getresponse()

            if response.status in {301, 302, 303, 307, 308}:
                destination = response.getheader("Location")

                if not destination or hop == MAX_REDIRECTS:
                    raise PageRejected("Invalid redirect")

                current = urljoin(current, destination)
                validate_url(current)
                continue

            if response.status != 200:
                reason = {
                    401: "authentication_required",
                    403: "access_restricted",
                    404: "posting_not_found",
                    410: "posting_expired",
                    429: "provider_cooldown",
                    451: "access_restricted",
                }.get(response.status, "temporary_failure" if 500 <= response.status < 600 else "retrieval_failed")

                raise PageUnavailable(
                    "Website did not return a job page",
                    reason=reason,
                )

            content_type = response.getheader(
                "Content-Type", ""
            ).split(";")[0].strip().lower()

            if content_type not in {
                "text/html",
                "application/xhtml+xml",
            }:
                raise PageRejected("Unsupported content type")

            encoding = response.getheader(
                "Content-Encoding", "identity"
            ).lower().strip()

            if encoding != "identity":
                raise PageRejected("Unsupported compression")

            body = response.read(MAX_BYTES + 1)

            if len(body) > MAX_BYTES:
                raise PageRejected("Page exceeds size limit")

            check_permission()

            return {
                "final_url": current,
                "html": body.decode("utf-8", errors="replace"),
            }

        except (OSError, http.client.HTTPException):
            raise PageUnavailable(
                "Secure webpage connection failed",
                reason="connection_failed",
            ) from None
        finally:
            connection.close()

    raise PageRejected("Redirect limit reached")


class JobMetadataParser(HTMLParser):

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.collecting = False
        self.parts = []
        self.documents = []
        self.embedded = []
        self.total_scripts = 0
        self.script_type = ""
        self.dynamic_shell = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id") in {"root", "app", "__next", "__nuxt"}:
            self.dynamic_shell = True
        if tag == "script":
            self.script_type = (attrs.get("type") or "").lower()
            self.collecting = self.total_scripts < 64 and "src" not in attrs
            self.parts = []

    def handle_data(self, data):
        if self.collecting:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.collecting:
            self.collecting = False
            self.total_scripts += 1
            source = "".join(self.parts).strip()

            try:
                if self.script_type == "application/ld+json":
                    self.documents.append(json.loads(source))
                elif self.script_type == "application/json":
                    self.embedded.append(json.loads(source))
                elif match := re.fullmatch(
                    r"(?:window\.)?__(?:INITIAL_STATE|PRELOADED_STATE|INITIAL_DATA)__\s*=\s*(\{.*\})\s*;?",
                    source, re.DOTALL,
                ):
                    self.embedded.append(json.loads(match[1]))
            except (ValueError, RecursionError):
                pass


class TextParser(HTMLParser):

    def __init__(self, *, multiline=False):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.multiline = multiline
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"} and self.hidden is None:
            self.hidden = tag
        if self.multiline and self.hidden is None:
            if tag in {"p", "div", "br", "h1", "h2", "h3", "h4", "ul", "ol"}:
                self.parts.append("\n")
            elif tag == "li":
                self.parts.append("\n- ")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if self.multiline and self.hidden is None and tag in {
            "p", "div", "li", "h1", "h2", "h3", "h4",
        }:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.hidden is None:
            self.parts.append(data)


def clean_text(value, limit, *, multiline=False):
    if not isinstance(value, str):
        return ""

    parser = TextParser(multiline=multiline)
    parser.feed(value)

    text = "".join(parser.parts) if multiline else " ".join(parser.parts)

    text = "".join(
        c for c in text
        if unicodedata.category(c) not in {"Cc", "Cf"}
        or c in "\n\r\t"
    )

    if multiline:
        return "\n".join(" ".join(line.split()) for line in text.splitlines()
                         if line.strip())[:limit]
    return " ".join(text.split())[:limit]


def posting_date(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        timestamp = int(parsed.timestamp())
    except (ValueError, OverflowError, OSError):
        return None
    return timestamp if 0 <= timestamp <= 253402300799 else None



class JobMicrodataParser(HTMLParser):
    """Extract explicitly labelled job information from HTML."""

    VOID = {
        "area", "base", "br", "col", "embed", "hr",
        "img", "input", "link", "meta", "param",
        "source", "track", "wbr",
    }

    IGNORED = {
        "script", "style", "template", "noscript",
        "iframe", "svg", "nav", "footer",
    }

    FIELDS = {
        "title", "description", "employmentType",
        "name", "addressLocality", "addressRegion",
        "addressCountry", "jobLocationType",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.jobs = []
        self.invalid = False

    def handle_starttag(self, tag, attrs):
        if len(self.stack) >= 128:
            self.invalid = True
            return

        attrs = dict(attrs)

        parent = self.stack[-1] if self.stack else {}

        hidden = (
            parent.get("hidden", False)
            or tag in self.IGNORED
            or "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
        )

        job = parent.get("job")

        types = (attrs.get("itemtype") or "").split()
        properties = (attrs.get("itemprop") or "").split()

        if (
            not hidden
            and "itemscope" in attrs
            and any(
                value.rstrip("/").endswith("/JobPosting")
                and value.startswith((
                    "https://schema.org/",
                    "http://schema.org/",
                ))
                for value in types
            )
        ):
            job = {}
            self.jobs.append(job)

        organization = (
            parent.get("organization", False)
            or "hiringOrganization" in properties
        )

        location = (
            parent.get("location", False)
            or "jobLocation" in properties
        )

        fields = []

        if not hidden and job is not None:
            for name in properties:
                if name not in self.FIELDS:
                    continue

                if name == "name":
                    if not organization:
                        continue
                    name = "company"

                if name.startswith("address") and not location:
                    continue

                fields.append(name)

                value = attrs.get("content") or attrs.get("value")

                if isinstance(value, str):
                    job.setdefault(name, []).append(value[:30000])

        frame = {
            "tag": tag,
            "job": job,
            "hidden": hidden,
            "organization": organization,
            "location": location,
            "fields": fields,
        }

        if tag not in self.VOID:
            self.stack.append(frame)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if not self.stack or self.stack[-1]["hidden"]:
            return

        current = self.stack[-1]["job"]

        if current is None:
            return

        seen = set()

        for frame in reversed(self.stack):
            if frame["job"] is not current:
                break

            for field in frame["fields"]:
                if field in seen:
                    continue

                seen.add(field)

                parts = current.setdefault(field, [])

                if len(parts) < 2000:
                    parts.append(data[:30000])


def extract_microdata_job(html):
    parser = JobMicrodataParser()
    parser.feed(html)
    parser.close()

    if parser.invalid or len(parser.jobs) != 1:
        raise PageUnavailable(
            "No unique explicitly labelled job posting"
        )

    job = parser.jobs[0]

    def field(name, limit):
        value = " ".join(job.get(name, []))

        value = "".join(
            character for character in value
            if unicodedata.category(character)
                not in {"Cc", "Cf"}
            or character in "\n\r\t"
        )

        return " ".join(value.split())[:limit]

    title = field("title", 160)
    description = field("description", 30000)

    if not title or not description:
        raise PageUnavailable(
            "Insufficient labelled job information"
        )

    location = ", ".join(
        value for value in (
            field("addressLocality", 100),
            field("addressRegion", 100),
            field("addressCountry", 100),
        )
        if value
    )

    return {
        "title": title,
        "company": field("company", 160),
        "description": description,
        "location": location,
        "employment_type": field("employmentType", 100),
        "work_mode": (
            "remote"
            if field("jobLocationType", 100).upper()
                == "TELECOMMUTE"
            else "unknown"
        ),
    }



class ConventionalJobParser(HTMLParser):
    """Extract explicitly identifiable conventional job sections."""

    VOID = {
        "area", "base", "br", "col", "embed",
        "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.titles = []
        self.description = []
        self.locations = []
        self.metadata = {}
        self.employer_parts = []
        self.job_regions = 0
        self.semantic = False
        self.headings = []
        self.title_count = 0
        self.invalid = False

    def handle_starttag(self, tag, attrs):
        if len(self.stack) >= 128:
            self.invalid = True
            return

        attrs = dict(attrs)

        parent = self.stack[-1] if self.stack else {}

        classes = set(
            (attrs.get("class") or "").lower().split()
        )

        identifier = (attrs.get("id") or "").lower()

        hidden = (
            parent.get("hidden", False)
            or tag in {
                "script", "style", "template",
                "noscript", "iframe", "svg",
                "nav", "footer", "button", "form", "aside",
            }
            or "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
        )

        if tag == "meta":
            key = (
                attrs.get("property")
                or attrs.get("name")
                or ""
            ).lower()

            if key in {
                "og:title",
                "og:site_name",
            }:
                value = attrs.get("content")

                if isinstance(value, str):
                    self.metadata.setdefault(
                        key, value[:500]
                    )

        region_markers = {
            "job-detail", "job-detail-body", "job-details",
            "job-posting", "job-description-container",
        }
        explicit_region = identifier in region_markers or bool(classes & region_markers)
        region = (
            parent.get("region", False)
            or explicit_region
            or (self.semantic and tag == "main")
        )

        if (
            region
            and not parent.get("region", False)
            and identifier != "job-detail-body"
        ):
            self.job_regions += 1

        content_region = (
            parent.get("content_region", False)
            or (region and "content" in classes)
        )

        description = (
            parent.get("description", False)
            or (self.semantic and region and tag in {"p", "li", "h2", "h3", "h4"})
            or (content_region and "section" in classes)
            or (
                region
                and (
                    "description" in classes
                    or bool(classes.intersection({
                        "basic-qualifications",
                        "preferred-qualifications",
                        "qualifications", "responsibilities",
                    }))
                    or identifier in {
                        "job-description",
                        "job-qualifications",
                        "basic-qualifications",
                        "preferred-qualifications",
                    }
                    or bool(classes.intersection({
                        "job-description",
                        "job-qualifications",
                        "basic-qualifications",
                        "preferred-qualifications",
                    }))
                )
            )
        )

        title = (
            parent.get("title", False)
            or (region and tag == "h1")
        )
        if region and tag == "h1" and not hidden:
            self.title_count += 1

        location = (
            parent.get("location", False)
            or (
                region
                and (
                    bool(classes.intersection({
                        "location",
                        "job-location",
                        "job-locations",
                        "locations",
                        "location-text",
                        "job-location-text",
                        "location-name",
                        "location-icon",
                    }))
                    or identifier in {
                        "job-location",
                        "job-locations",
                    }
                )
            )
        )

        employer = (
            parent.get("employer", False)
            or (region and bool({"meta", "employer-name", "company-name", "hiring-organization"} & classes))
        )

        if not hidden and description and tag in {
            "p", "li", "br", "h2", "h3", "h4", "div",
        }:
            self.description.append("\n- " if tag == "li" else "\n")

        if tag not in self.VOID:
            self.stack.append({
                "tag": tag,
                "hidden": hidden,
                "region": region,
                "description": description,
                "title": title,
                "location": location,
                "content_region": content_region,
                "employer": employer,
                "heading": region and (tag in {"h2", "h3", "h4", "strong"} or parent.get("heading", False)),
            })

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                frame = self.stack[index]

                if frame["description"] and tag in {
                    "p", "li", "h2", "h3", "h4", "div",
                }:
                    self.description.append("\n")

                del self.stack[index:]
                return

    def handle_data(self, data):
        if not self.stack:
            return

        frame = self.stack[-1]

        if frame["hidden"]:
            return

        if frame["title"]:
            self.titles.append(data)

        if frame["description"]:
            self.description.append(data)
        if frame["heading"]:
            self.headings.append(data)

        if frame["location"]:
            self.locations.append(data)

        if frame["employer"]:
            self.employer_parts.append(data)


def extract_conventional_job(html, url=None):
    parser = ConventionalJobParser()

    parser.feed(html)
    parser.close()

    if not parser.invalid and parser.job_regions == 0:
        parser = ConventionalJobParser()
        parser.semantic = True
        parser.feed(html)
        parser.close()
        if not re.search(r"\b(?:qualifications|responsibilities|job description|what you.ll (?:do|bring)|what we are looking for|job requirements)\b",
                         " ".join(parser.headings), re.IGNORECASE):
            raise PageUnavailable("Page has no job sections", reason="extraction_failed")

    if parser.invalid or parser.job_regions != 1 or parser.title_count != 1:
        raise PageUnavailable(
            "No identifiable job detail section",
            reason="extraction_failed",
        )

    title = " ".join(
        " ".join(parser.titles).split()
    )[:160]

    description = "\n".join(
        " ".join(line.split())
        for line in "".join(
            parser.description
        ).splitlines()
        if line.strip()
    )[:30000]

    if not title or len(description) < 80:
        raise PageUnavailable(
            "Insufficient job detail content",
            reason="extraction_failed",
        )

    company = " ".join(" ".join(parser.employer_parts).split())[:160]
    if company.startswith("Job ID:"):
        company = company.partition("|")[2].strip()
    location = " ".join(
        " ".join(parser.locations).split()
    )[:500]

    # Identify the employer only from a validated
    # official Amazon hostname, not arbitrary page text.
    if url:
        hostname = validate_url(url).hostname

        if hostname in {
            "amazon.jobs",
            "www.amazon.jobs",
        }:
            employer_text = " ".join(
                " ".join(parser.employer_parts).split()
            )

            prefix, separator, employer = (
                employer_text.partition("|")
            )

            company = (
                employer.strip()[:160]
                if separator and prefix.startswith("Job ID:")
                and employer.strip()
                else "Amazon"
            )

            if location.startswith("CRI,"):
                location = (
                    location.removeprefix("CRI,").strip()
                    + ", Costa Rica"
                )

    return {
        "title": title,
        "company": company,
        "description": description,
        "location": location,
        "employment_type": "",
        "work_mode": "unknown",
    }


def read_job_documents(documents, *, embedded=False):
    pending = list(documents)
    candidates = []
    visited = 0

    while pending and visited < 4000:
        visited += 1
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(item[:200])
        elif isinstance(item, dict):
            kind = item.get("@type", [])
            if isinstance(kind, str):
                kind = [kind]
            if isinstance(kind, list) and any(
                value in ("JobPosting", "https://schema.org/JobPosting", "http://schema.org/JobPosting")
                for value in kind
            ):
                candidates.append(item)
            elif embedded:
                title = item.get("title") or item.get("jobTitle")
                description = item.get("description") or item.get("jobDescription")
                job_specific = any(item.get(key) for key in (
                    "jobId", "requisitionId", "jobLocation", "employmentType", "hiringOrganization",
                    "jobTitle", "jobDescription",
                ))
                if job_specific and isinstance(title, str) and isinstance(description, str):
                    candidates.append({**item, "title": title, "description": description})
            if embedded:
                pending.extend(value for value in item.values() if isinstance(value, (list, dict)))
            else:
                pending.extend(item[key] for key in ("@graph", "mainEntity")
                               if isinstance(item.get(key), (list, dict)))
    if pending:
        raise PageUnavailable("Structured data exceeds extraction limits", reason="extraction_incomplete")
    unique = []
    seen = set()
    for item in candidates:
        fingerprint = json.dumps(item, sort_keys=True)
        if fingerprint not in seen:
            unique.append(item)
            seen.add(fingerprint)
    return unique


def select_job_document(candidates, url, *, embedded=False):
    if not candidates:
        return None
    numbers = set()
    if url:
        parsed = validate_url(url)
        keys = {"pid", "jobid", "job_id", "requisitionid", "reqid", "gh_jid"}
        numbers.update(value for key, value in parse_qsl(parsed.query) if key.lower() in keys and value)
        numbers.update(part for part in parsed.path.split("/") if part.isdecimal() or
                       re.fullmatch(r"[0-9a-fA-F-]{36}", part))
        def matches(item):
            link = item.get("url") or item.get("jobUrl")
            if isinstance(link, str) and urljoin(url, link).rstrip("/") == url.rstrip("/"):
                return True
            for key in ("identifier", "jobId", "id", "requisitionId"):
                value = item.get(key)
                if isinstance(value, dict):
                    value = value.get("value")
                if isinstance(value, (str, int)) and str(value) in numbers:
                    return True
            return False
        selected = [item for item in candidates if matches(item)]
        if len(selected) == 1:
            return selected[0]
    if len(candidates) == 1 and not (embedded and numbers):
        return candidates[0]
    raise PageUnavailable("Could not identify one posting for the URL", reason="extraction_incomplete")


def extract_job(html, url=None):
    """Read explicit job evidence from structured data, HTML, or inert application state."""
    parser = JobMetadataParser()
    parser.feed(html)
    parser.close()
    job = select_job_document(read_job_documents(parser.documents), url)
    if job is None:
        try:
            return extract_microdata_job(html)
        except PageUnavailable:
            pass
        try:
            return extract_conventional_job(html, url=url)
        except PageUnavailable:
            pass
        job = select_job_document(read_job_documents(parser.embedded, embedded=True), url, embedded=True)
    if job is None:
        raise PageUnavailable("Page has no extractable job posting",
                              reason="dynamic_content" if parser.dynamic_shell else "extraction_failed")

    organization = job.get("hiringOrganization")

    if not isinstance(organization, dict):
        company = job.get("companyName") or job.get("employerName") or job.get("company") or organization
        organization = company if isinstance(company, dict) else {"name": company}

    title = clean_text(job.get("title"), 160)

    company = clean_text(
        organization.get("name"), 160
    )

    expiry = job.get("validThrough")
    if isinstance(expiry, str):
        end = posting_date(expiry)
        # A date without a time includes the stated closing day.
        if end is not None and len(expiry) == 10:
            end += 86400
        if end is not None and end < datetime.now(timezone.utc).timestamp():
            raise PageUnavailable("Posting has expired", reason="posting_expired")

    description = clean_text(job.get("description"), 30000, multiline=True)
    sections = [description] if description else []
    for key, heading in (
        ("responsibilities", "Responsibilities"),
        ("qualifications", "Required qualifications"),
        ("skills", "Skills"),
        ("educationRequirements", "Education requirements"),
        ("experienceRequirements", "Experience requirements"),
        ("preferredQualifications", "Preferred qualifications"),
        ("jobBenefits", "Benefits"),
        ("incentiveCompensation", "Incentive compensation"),
        ("applicationInstructions", "Application instructions"),
        ("workAuthorization", "Work authorization"),
    ):
        items = job.get(key)
        if not isinstance(items, list):
            items = [items]
        def readable(item):
            if isinstance(item, dict):
                if key == "educationRequirements":
                    item = item.get("credentialCategory")
                elif key == "experienceRequirements":
                    months = item.get("monthsOfExperience")
                    item = f"{months} months of experience" if type(months) is int and months >= 0 else None
            return clean_text(item, 30000, multiline=True)

        content = "\n".join(
            text for item in items[:100]
            if (text := readable(item))
            and " ".join(text.casefold().split()) not in " ".join(description.casefold().split())
        )
        if content:
            sections.append(f"{heading}:\n{content}")
    description = "\n\n".join(sections)[:30000]

    if not title or not description:
        raise PageUnavailable("Posting title or description missing", reason="extraction_incomplete")

    locations = job.get("jobLocation") or job.get("locations") or job.get("location") or []

    if isinstance(locations, (dict, str)):
        locations = [locations]

    names = []

    if isinstance(locations, list):
        for entry in locations[:20]:
            if isinstance(entry, str):
                name = clean_text(entry, 200)
                if name and name not in names:
                    names.append(name)
                continue
            if not isinstance(entry, dict):
                continue

            address = entry.get("address", entry)

            if isinstance(address, str):
                name = clean_text(address, 200)
            elif isinstance(address, dict):
                country = address.get("addressCountry")
                if isinstance(country, dict):
                    country = country.get("name")
                name = clean_text(entry.get("displayName") or entry.get("name"), 200) or ", ".join(
                    part for part in (
                        clean_text(address.get("addressLocality"), 100),
                        clean_text(address.get("addressRegion"), 100),
                        clean_text(country, 100),
                    ) if part
                )
            else:
                name = ""

            if name and name not in names:
                names.append(name)

    employment = job.get("employmentType")
    if isinstance(employment, list):
        employment = ", ".join(item for item in employment[:20] if isinstance(item, str))
    identifier = job.get("identifier") or job.get("jobId") or job.get("requisitionId")
    if isinstance(identifier, dict):
        identifier = identifier.get("value")
    if type(identifier) is int:
        identifier = str(identifier)
    salary = job.get("baseSalary")
    compensation = clean_text(salary, 500)
    if isinstance(salary, dict):
        amount = salary.get("value")
        if isinstance(amount, dict):
            amounts = [str(amount[key]) for key in ("minValue", "maxValue", "value")
                       if type(amount.get(key)) in {int, float}]
            compensation = " ".join(part for part in (
                clean_text(salary.get("currency"), 12), " – ".join(amounts),
                clean_text(amount.get("unitText"), 40),
            ) if part) if amounts else ""
    application_url = job.get("applyUrl") or job.get("applicationUrl")
    try:
        application_url = validate_url(application_url).geturl() if application_url else ""
    except PageRejected:
        application_url = ""
    return {
        "title": title,
        "company": company,
        "description": description,
        "location": "; ".join(names)[:500],
        "employment_type": clean_text(
            employment, 100
        ),
        "published_at": posting_date(job.get("datePosted")),
        "identifier": clean_text(identifier, 200),
        "valid_through": clean_text(job.get("validThrough"), 60),
        "seniority": clean_text(job.get("seniorityLevel"), 120),
        "compensation": compensation,
        "application_url": application_url,
        "department": clean_text(job.get("department") or job.get("occupationalCategory"), 300),
        "work_mode": (
            "remote"
            if job.get("jobLocationType") == "TELECOMMUTE"
            else "unknown"
        ),
    }


def extract_visible_evidence(html):
    """Return bounded visible text, not an asserted job posting."""
    class VisibleEvidenceParser(HTMLParser):
        VOID = {
            "area", "base", "br", "col", "embed",
            "hr", "img", "input", "link", "meta",
            "param", "source", "track", "wbr",
        }

        IGNORED = {
            "head", "script", "style", "template",
            "noscript", "iframe", "svg", "nav",
            "footer", "form", "button", "aside",
        }

        BLOCKS = {
            "main", "article", "section", "div",
            "p", "li", "br", "h1", "h2", "h3",
            "h4", "h5", "h6", "tr",
        }

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.stack = []
            self.parts = []
            self.size = 0
            self.invalid = False
            self.truncated = False

        def append(self, value):
            remaining = 24000 - self.size

            if len(value) > remaining:
                self.truncated = True

            if remaining > 0:
                selected = value[:remaining]
                self.parts.append(selected)
                self.size += len(selected)

        def handle_starttag(self, tag, attrs):
            if len(self.stack) >= 128:
                self.invalid = True
                return

            attributes = dict(attrs)

            hidden = (
                (self.stack and self.stack[-1][1])
                or tag in self.IGNORED
                or "hidden" in attributes
                or attributes.get("aria-hidden") == "true"
                or (
                    "display:none" in
                    (attributes.get("style") or "")
                    .replace(" ", "").lower()
                )
                or (
                    "visibility:hidden" in
                    (attributes.get("style") or "")
                    .replace(" ", "").lower()
                )
            )

            if not hidden and tag in self.BLOCKS:
                self.append("\n")

            if tag not in self.VOID:
                self.stack.append((tag, bool(hidden)))

        def handle_startendtag(self, tag, attrs):
            self.handle_starttag(tag, attrs)

            if tag not in self.VOID:
                self.handle_endtag(tag)

        def handle_endtag(self, tag):
            for position in range(
                len(self.stack) - 1, -1, -1
            ):
                if self.stack[position][0] == tag:
                    hidden = self.stack[position][1]
                    del self.stack[position:]

                    if not hidden and tag in self.BLOCKS:
                        self.append("\n")

                    return

        def handle_data(self, data):
            if self.stack and self.stack[-1][1]:
                return

            self.append(data)

    parser = VisibleEvidenceParser()
    parser.feed(html)
    parser.close()

    if parser.invalid:
        raise PageRejected("Invalid page structure")

    text = "".join(parser.parts)

    text = "".join(
        character
        for character in text
        if unicodedata.category(character) not in {"Cc", "Cf"}
        or character in "\n\r\t"
    )

    lines = [
        " ".join(line.split())
        for line in text.splitlines()
        if line.strip()
    ]

    if len(lines) > 300:
        parser.truncated = True

    text = "\n".join(lines[:300])

    if len(text.strip()) < 80:
        raise PageUnavailable(
            "Insufficient public page evidence",
            reason="extraction_incomplete",
        )

    return {
        "text": text,
        "truncated": parser.truncated,
        "posting_verified": False,
        "evidence_kind": "visible_public_text",
    }


def retrieve_bounded(
    url, *, check_permission, allow_evidence=False,
):
    """Run untrusted webpage parsing with a hard process deadline."""

    import os
    import select
    import subprocess
    import sys
    import time

    from pathlib import Path
    from tempfile import TemporaryDirectory

    if type(allow_evidence) is not bool:
        raise ValueError("Invalid evidence option")

    check_permission()
    validate_url(url)

    deadline = time.monotonic() + 24
    received = b""

    with TemporaryDirectory(
        prefix="aegis-web-import-"
    ) as directory:

        process = subprocess.Popen(
            [
                sys.executable,
                "-I",
                str(Path(__file__).resolve()),
                "--retrieve-worker",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=directory,
            env={
                "PATH": os.defpath,
                "HOME": directory,
                "LANG": "C.UTF-8",
            },
        )

        try:
            process.stdin.write(
                json.dumps({
                    "url": url,
                    "allow_evidence": allow_evidence,
                }).encode()
                + b"\n"
            )
            process.stdin.flush()

            while True:
                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    raise PageUnavailable(
                        "Retrieval deadline exceeded"
                    )

                ready, _, _ = select.select(
                    [process.stdout],
                    [],
                    [],
                    remaining,
                )

                if not ready:
                    raise PageUnavailable(
                        "Retrieval deadline exceeded"
                    )

                data = os.read(
                    process.stdout.fileno(), 4096
                )

                if not data:
                    raise PageUnavailable(
                        "Retrieval worker stopped"
                    )

                received += data

                if len(received) > 262144:
                    raise PageRejected(
                        "Worker output exceeds limit"
                    )

                while b"\n" in received:
                    line, received = received.split(
                        b"\n", 1
                    )

                    try:
                        result = json.loads(line)
                    except (ValueError, RecursionError):
                        raise PageUnavailable(
                            "Invalid worker response"
                        ) from None

                    event = result.get("event")

                    if event == "authorize":
                        check_permission()

                        process.stdin.write(b"allow\n")
                        process.stdin.flush()

                    elif event == "rejected":
                        raise PageRejected(
                            "Page retrieval rejected"
                        )

                    elif event == "unavailable":
                        reason = result.get("reason")

                        if reason not in {
                            "dns_failed",
                            "connection_failed",
                            "posting_not_found",
                            "posting_expired",
                            "provider_cooldown",
                            "access_restricted",
                            "authentication_required",
                            "extraction_failed",
                            "extraction_incomplete",
                            "dynamic_content",
                            "temporary_failure",
                            "retrieval_failed",
                        }:
                            reason = "retrieval_failed"

                        raise PageUnavailable(
                            "Job page unavailable",
                            reason=reason,
                        )

                    elif event == "evidence":
                        check_permission()

                        if not allow_evidence:
                            raise PageRejected(
                                "Unexpected evidence response"
                            )

                        evidence = result["evidence"]

                        if (
                            type(evidence) is not dict
                            or set(evidence) != {
                                "text", "truncated",
                                "posting_verified",
                                "evidence_kind", "final_url",
                            }
                            or type(evidence["text"]) is not str
                            or not 80 <= len(evidence["text"]) <= 24000
                            or type(evidence["truncated"]) is not bool
                            or evidence["posting_verified"] is not False
                            or evidence["evidence_kind"] != "visible_public_text"
                        ):
                            raise PageRejected(
                                "Invalid evidence response"
                            )

                        validate_url(evidence["final_url"])

                        return {
                            "public_evidence": evidence,
                        }

                    elif event == "result":
                        check_permission()
                        return result["job"]

                    else:
                        raise PageUnavailable(
                            "Unexpected worker response"
                        )
        finally:
            if process.poll() is None:
                process.kill()

            process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()


def _check_robots(url, check_permission):
    """Conservative robots exclusion check before page retrieval."""

    from urllib.parse import unquote

    parsed = validate_url(url)

    check_permission()

    addresses = resolve_public_addresses(
        parsed.hostname
    )

    check_permission()

    connection = PinnedHTTPSConnection(
        parsed.hostname, addresses[0],
    )

    try:
        connection.request(
            "GET",
            "/robots.txt",
            headers={
                "User-Agent": "AegisAI/0.5",
                "Accept": "text/plain",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )

        response = connection.getresponse()

        if response.status in {404, 410}:
            return

        if response.status != 200:
            reason = ("authentication_required" if response.status == 401
                      else "access_restricted" if response.status == 403
                      else "provider_cooldown" if response.status == 429 else "temporary_failure")
            raise PageUnavailable("Retrieval permissions unavailable", reason=reason)

        media = response.getheader(
            "Content-Type", ""
        ).split(";")[0].strip().lower()

        if media != "text/plain":
            raise PageRejected(
                "Invalid robots response"
            )

        if response.getheader(
            "Content-Encoding", "identity"
        ).lower().strip() != "identity":
            raise PageRejected(
                "Unexpected robots compression"
            )

        body = response.read(262145)

        if len(body) > 262144:
            raise PageRejected(
                "Robots response exceeds limit"
            )

    except (OSError, http.client.HTTPException):
        raise PageUnavailable(
            "Retrieval permissions unavailable"
        ) from None

    finally:
        connection.close()

    agents = []
    rules_started = False

    route = parsed.path or "/"

    if parsed.query:
        route += "?" + parsed.query

    for raw in body.decode(
        "utf-8", errors="replace"
    ).splitlines():

        line = raw.split("#", 1)[0].strip()

        field, separator, value = line.partition(":")

        if not separator:
            continue

        field = field.strip().lower()
        value = value.strip()

        if field == "user-agent":
            if rules_started:
                agents = []
                rules_started = False

            agents.append(value.lower())
            continue

        if field in {"allow", "disallow", "crawl-delay"}:
            rules_started = True

        applies = any(
            agent == "*"
            or (
                agent
                and agent in "aegisai"
            )
            for agent in agents
        )

        if not applies:
            continue

        if field == "crawl-delay":
            try:
                if float(value) > 0:
                    raise PageUnavailable("Website requests delayed access", reason="access_restricted")
            except ValueError:
                raise PageRejected(
                    "Invalid crawl delay"
                ) from None

        if field == "disallow" and value:
            for path in (route, unquote(route)):
                pattern = re.escape(unquote(value))
                pattern = pattern.replace(
                    r"\*", ".*"
                )

                if pattern.endswith(r"\$"):
                    pattern = pattern[:-2] + "$"

                if re.match(pattern, path):
                    raise PageUnavailable("Website restricts automated access", reason="access_restricted")


def _worker():
    import sys

    def emit(event, **fields):
        print(
            json.dumps({
                "event": event,
                **fields,
            }),
            flush=True,
        )

    def permission():
        emit("authorize")

        if sys.stdin.readline() != "allow\n":
            raise PageRejected(
                "Retrieval permission denied"
            )

    try:
        request = json.loads(
            sys.stdin.readline(8192)
        )

        page = fetch_public_page(
            request["url"],
            check_permission=permission,
        )

        try:
            job = extract_job(
                page["html"],
                url=page.get("final_url"),
            )
        except PageUnavailable as exc:
            if (
                request.get("allow_evidence") is True
                and exc.reason in {
                    "retrieval_failed",
                    "extraction_failed",
                    "extraction_incomplete",
                }
            ):
                permission()

                evidence = extract_visible_evidence(
                    page["html"],
                )

                emit(
                    "evidence",
                    evidence={
                        **evidence,
                        "final_url": page["final_url"],
                    },
                )
                return

            emit(
                "unavailable",
                reason=exc.reason if exc.reason != "retrieval_failed" else "extraction_failed",
            )
            return

        emit("result", job={**job, "final_url": page["final_url"]})

    except PageRejected:
        emit("rejected")

    except PageUnavailable as exc:
        emit("unavailable", reason=exc.reason)

    except Exception:
        emit("unavailable", reason="retrieval_failed")


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--retrieve-worker"]:
        _worker()
