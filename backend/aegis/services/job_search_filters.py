"""Conservative local job search classification."""

import re
from functools import lru_cache

US_STATES = frozenset("""
AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY
LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND
OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC
""".split())

US_COUNTRY = re.compile(
    r"\b(?i:United States(?: of America)?)\b"
    r"|(?<![a-zA-Z])(?:USA|U\.S\.A\.?|U\.S\.|US)"
    r"(?![a-zA-Z])"
)

US_STATE_NAMES = frozenset("""
alabama|alaska|arizona|arkansas|california|colorado|
connecticut|delaware|florida|hawaii|idaho|illinois|
indiana|iowa|kansas|kentucky|louisiana|maine|maryland|
massachusetts|michigan|minnesota|mississippi|missouri|
montana|nebraska|nevada|new hampshire|new jersey|
new mexico|new york|north carolina|north dakota|ohio|
oklahoma|oregon|pennsylvania|rhode island|south carolina|
south dakota|tennessee|texas|utah|vermont|virginia|
washington|west virginia|wisconsin|wyoming|
district of columbia
""".replace("\n", "").split("|"))

EXCLUDED = re.compile(
    r"\b(?:outside (?:the )?US|non[- ]US|"
    r"excluding (?:the )?US|except (?:the )?US|"
    r"not available in (?:the )?US)\b",
    re.I,
)

def us_eligible(location):
    if not location or EXCLUDED.search(location):
        return False

    if US_COUNTRY.search(location):
        return True

    for part in re.split(r"[;,|]", location):
        part = part.strip()

        if part.casefold() in US_STATE_NAMES:
            return True

        if re.search(
            r",\s*(?:" + "|".join(sorted(US_STATES))
            + r")(?:\s+\d{5})?(?:\s|$|[,;|])",
            location,
        ):
            return True

    return False


EXPERIENCE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|[-–]\s*\d{1,2})?\s*"
    r"(?:years?|yrs?)\s+(?:of\s+)?"
    r"(?:(?:relevant|professional|related|work|"
    r"industry|hands-on|practical)\s+)*experience\b",
    re.I,
)

@lru_cache(maxsize=256)
def experience_minimum(description):
    if not description:
        return None

    found = []

    for line in description.splitlines():
        if re.search(
            r"\b(?:preferred|optional|nice to have|"
            r"not required|or equivalent|either)\b",
            line,
            re.I,
        ):
            continue

        for match in EXPERIENCE.finditer(line):
            value = int(match.group(1))

            if 0 <= value <= 50:
                found.append(value)

    return max(found) if found else None


EXPERIENCE_FILTERS = {
    "all", "0-2", "3-5", "6-10", "11+", "unknown"
}

def experience_matches(description, selected):
    if selected == "all":
        return True

    value = experience_minimum(description)

    if selected == "unknown":
        return value is None

    if value is None:
        return False

    return {
        "0-2": 0 <= value <= 2,
        "3-5": 3 <= value <= 5,
        "6-10": 6 <= value <= 10,
        "11+": value >= 11,
    }.get(selected, False)


# ADVANCED_JOB_FILTERS

WORK_MODE_FILTERS = {
    "all", "remote", "hybrid", "onsite", "unknown"
}

EMPLOYMENT_FILTERS = {
    "all", "full_time", "part_time", "contract",
    "internship", "temporary", "unknown"
}

POSTED_FILTERS = {
    "all", "1", "7", "14", "30", "unknown"
}


def normalize_employment(value):
    normalized = re.sub(
        r"[^a-z0-9]+", "", (value or "").lower()
    )

    return {
        "fulltime": "full_time",
        "parttime": "part_time",
        "contract": "contract",
        "contractor": "contract",
        "intern": "internship",
        "internship": "internship",
        "temporary": "temporary",
        "temp": "temporary",
    }.get(normalized, "unknown")


def employment_matches(value, selected):
    return (
        selected == "all"
        or normalize_employment(value) == selected
    )


def posted_matches(value, selected, now):
    if selected == "all":
        return True

    known = (
        isinstance(value, int)
        and 0 < value <= now
    )

    if selected == "unknown":
        return not known

    return (
        known
        and now - value <= int(selected) * 86400
    )



# Evidence-based job metadata.
# Unknown information is never interpreted as eligibility.

SPONSORSHIP_FILTERS = {
    "all", "available", "unavailable", "unknown"
}

SPONSORSHIP_POSITIVE = re.compile(
    r"\b(?:visa|employment|immigration|h-?1b)\s+"
    r"sponsorship\s+(?:is\s+)?(?:available|provided|offered)\b"
    r"|\bwe\s+(?:offer|provide)\s+"
    r"(?:visa|employment|immigration|h-?1b)\s+sponsorship\b",
    re.I,
)

SPONSORSHIP_NEGATIVE = re.compile(
    r"\b(?:no|without)\s+"
    r"(?:visa|employment|immigration|h-?1b)\s+sponsorship\b"
    r"|\b(?:visa|employment|immigration|h-?1b)\s+"
    r"sponsorship\s+(?:is\s+)?not\s+"
    r"(?:available|provided|offered)\b"
    r"|\b(?:cannot|will not|do not|does not|unable to)\s+"
    r"(?:provide|offer)\s+"
    r"(?:visa|employment|immigration|h-?1b)\s+sponsorship\b",
    re.I,
)

SPONSORSHIP_CONDITIONAL = re.compile(
    r"\b(?:may|might|potentially|case.by.case|"
    r"subject to|depending on|if eligible)\b",
    re.I,
)


@lru_cache(maxsize=128)
def sponsorship_evidence(description):
    positive = False
    negative = False

    for sentence in re.split(
        r"[\n.!?]+", description or ""
    ):
        if SPONSORSHIP_CONDITIONAL.search(sentence):
            continue

        if SPONSORSHIP_NEGATIVE.search(sentence):
            negative = True
        elif SPONSORSHIP_POSITIVE.search(sentence):
            positive = True

    if positive == negative:
        return "unknown"

    return "available" if positive else "unavailable"


ANNUAL_SALARY = re.compile(
    r"(?:USD\s*\$?|\$)\s*"
    r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?"
    r"\s*(?:-|–|—|to)\s*"
    r"(?:USD\s*\$?|\$)?\s*"
    r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?"
    r"\s*(?:USD\s*)?"
    r"(?:per year|annually|/year|/yr|a year)\b",
    re.I,
)

OTHER_CURRENCY = re.compile(
    r"\b(?:CAD|AUD|NZD|HKD|SGD|EUR|GBP)\b"
    r"|[€£]",
    re.I,
)


@lru_cache(maxsize=128)
def annual_salary_evidence(description):
    ranges = set()

    for line in (description or "").splitlines():
        if OTHER_CURRENCY.search(line):
            continue

        for match in ANNUAL_SALARY.finditer(line):
            lower, lower_k, upper, upper_k = match.groups()

            # Require explicit units on both abbreviated values.
            if bool(lower_k) != bool(upper_k):
                continue

            low = float(lower.replace(",", ""))
            high = float(upper.replace(",", ""))

            if lower_k:
                low *= 1000
                high *= 1000

            if 1000 <= low <= high <= 10000000:
                ranges.add((int(low), int(high)))

    # Multiple different ranges are ambiguous.
    return next(iter(ranges)) if len(ranges) == 1 else None


INDUSTRY_LABEL = re.compile(
    r"^\s*(?:company\s+)?industry\s*:\s*"
    r"([^\n\r]{1,100})\s*$",
    re.I | re.M,
)


@lru_cache(maxsize=128)
def industry_evidence(description):
    values = {
        match.group(1).strip().casefold()
        for match in INDUSTRY_LABEL.finditer(
            description or ""
        )
    }

    return next(iter(values)) if len(values) == 1 else None


def evidence_matches(
    description,
    sponsorship="all",
    salary_min=0,
    salary_max=0,
    industry="",
):
    if sponsorship not in SPONSORSHIP_FILTERS:
        return False

    if sponsorship != "all":
        if sponsorship_evidence(description) != sponsorship:
            return False

    if salary_min or salary_max:
        bounds = annual_salary_evidence(description)

        if bounds is None:
            return False

        low, high = bounds

        # Match overlapping advertised salary ranges.
        if salary_min and high < salary_min:
            return False

        if salary_max and low > salary_max:
            return False

    if industry:
        evidence = industry_evidence(description)
        if evidence is None:
            return False
        if industry.casefold().strip() != evidence:
            return False

    return True
