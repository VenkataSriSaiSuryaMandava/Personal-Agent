"""Private, deterministic title generation."""

import re


STOP_WORDS = {
    "i", "me", "my", "we", "our", "the", "a", "an",
    "to", "for", "of", "at", "on", "in", "with",
    "today", "tomorrow", "yesterday", "this",
    "next", "last", "very", "really", "just",
    "have", "had", "has", "am", "was", "is",
    "need", "want", "should", "will", "must",
    "some", "more", "about", "and", "it",
    "got", "get", "going", "did", "do",
}

DATE_WORDS = {
    "january", "february", "march", "april",
    "may", "june", "july", "august",
    "september", "october", "november", "december",
    "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday",
    "morning", "afternoon", "evening",
    "tonight", "am", "pm",
}

KNOWN_COMPANIES = {
    "google": "Google",
    "amazon": "Amazon",
    "microsoft": "Microsoft",
    "apple": "Apple",
    "meta": "Meta",
    "netflix": "Netflix",
    "nvidia": "NVIDIA",
    "openai": "OpenAI",
    "tesla": "Tesla",
    "oracle": "Oracle",
    "salesforce": "Salesforce",
    "adobe": "Adobe",
    "linkedin": "LinkedIn",
    "walmart": "Walmart",
    "uber": "Uber",
    "airbnb": "Airbnb",
    "intel": "Intel",
    "cisco": "Cisco",
}


def compact(value):
    words = re.findall(
        r"[\w]+(?:[-'][\w]+)*",
        value,
        flags=re.UNICODE,
    )

    result = " ".join(words[:3])

    return result or "Personal Note"


def subject_words(value, limit=2):
    words = re.findall(
        r"[\w]+(?:[-'][\w]+)*",
        value.lower(),
    )

    return [
        word.title()
        for word in words
        if word not in STOP_WORDS
        and word not in DATE_WORDS
        and not any(c.isdigit() for c in word)
    ][:limit]


def company_from(text):
    for key, name in KNOWN_COMPANIES.items():
        if re.search(
            rf"\b{re.escape(key)}\b",
            text,
            re.I,
        ):
            return name

    match = re.search(
        r"\b(?:at|with|by|from|to)\s+"
        r"([A-Z][\w-]*(?: [A-Z][\w-]*)?)",
        text,
    )

    if match:
        candidate = match.group(1)

        if all(
            word.lower() not in STOP_WORDS
            and word.lower() not in DATE_WORDS
            for word in candidate.split()
        ):
            return candidate

    return ""


def note_title(text, category="General"):
    clean = " ".join(str(text).split())
    lower = clean.lower()
    category = str(category).lower()

    company = company_from(clean)

    def has(pattern):
        return bool(re.search(pattern, lower))

    # Career activities.

    if has(r"\binterviews?\b") or category == "interviews":
        if has(r"\b(prepar\w*|practice|study|revision)\b"):
            return compact(
                f"{company} Interview Preparation"
            )

        return compact(
            f"{company or 'Upcoming'} Interview"
        )

    if has(r"\b(rejected|rejection|declined)\b"):
        return compact(
            f"{company or 'Application'} Rejection"
        )

    if (
        category == "applications"
        or has(r"\b(applied|apply|application)\b")
    ):
        return compact(
            f"{company or 'Job'} Application"
        )

    if has(r"\b(job offer|offer letter)\b"):
        return compact(f"{company} Job Offer")

    # Recognizable personal activities.

    patterns = [
        (
            r"\b(?:renew|renewal)\b.*\bpassport\b",
            "Passport Renewal",
        ),
        (
            r"\belectricity\b.*\bbill\b",
            "Electricity Bill Payment",
        ),
        (
            r"\b(?:gym|workout|exercise)\b",
            "Morning Workout"
            if "morning" in lower
            else "Fitness Workout",
        ),
        (
            r"\b(?:dinner|lunch)\b.*\b(?:tomorrow|friend|plans)\b",
            "Dinner Plans" if "dinner" in lower
            else "Lunch Plans",
        ),
        (
            r"\b(?:doctor|dentist|medical)\b.*\bappointment\b",
            "Medical Appointment",
        ),
        (
            r"\b(?:birthday|anniversary)\b",
            "Birthday Plans"
            if "birthday" in lower
            else "Anniversary Plans",
        ),
        (
            r"\b(?:meeting|appointment)\b",
            "Scheduled Meeting"
            if "meeting" in lower
            else "Scheduled Appointment",
        ),
    ]

    for pattern, title in patterns:
        if has(pattern):
            return compact(title)

    # Meals: retain the actual food rather than the sentence.

    meal = re.search(
        r"\b(?:ate|eating|cooked|had for lunch|had for dinner)"
        r"\s+(.+)",
        lower,
    )

    if meal:
        food = subject_words(meal.group(1), 2)

        if food:
            return compact(
                " ".join(food) + " Meal"
            )

    # General actions expressed as compact noun phrases.

    actions = [
        (r"\b(?:pay|paid)\s+(.+)", "Payment"),
        (r"\b(?:renew|renewed)\s+(.+)", "Renewal"),
        (r"\b(?:buy|bought|purchase)\s+(.+)", "Purchase"),
        (r"\b(?:book|booked)\s+(.+)", "Booking"),
        (r"\b(?:read|reading)\s+(.+)", "Reading"),
        (r"\b(?:learn|learning|study)\s+(.+)", "Study"),
        (r"\b(?:prepare|preparing)\s+(.+)", "Preparation"),
        (r"\b(?:finish|complete)\s+(.+)", "Completion"),
        (r"\b(?:visit|visited)\s+(.+)", "Visit"),
        (r"\b(?:call|called)\s+(.+)", "Call"),
    ]

    for pattern, action in actions:
        match = re.search(pattern, lower)

        if match:
            subject = subject_words(match.group(1))

            if subject:
                return compact(
                    " ".join(subject) + " " + action
                )

    # Conservative fallback for unfamiliar notes.
    # Do not invent details.

    keywords = subject_words(clean, 3)

    if keywords:
        return compact(" ".join(keywords))

    return "Personal Note"
