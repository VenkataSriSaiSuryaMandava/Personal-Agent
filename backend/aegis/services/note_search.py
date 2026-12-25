"""Resolve dates and ground replies only in records visible to this Owner."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def question_result(question, notes, today, extract, categories, intent=None):
    lower = question.lower().strip(" ?.!")
    historical = bool(re.search(r"\b(tell|told|saved|said|recorded|wrote|created|logged|typed)\b", lower))
    if intent == "CREATED":
        historical = True
    elif intent == "EVENT":
        historical = False
    try:
        _, day, _, _ = extract(lower, today)
    except (ValueError, OverflowError):
        return [], "That date is invalid. Which date did you mean?"
    week = bool(re.search(r"\b(this|next) week\b", lower))
    if not day and not week and re.search(
        r"\b(today|tomorrow|yesterday|or|later|soon|next month|next year|on the \d+)\b", lower
    ):
        return [], "Which single date should I use? Enter a date such as 2027-01-04."
    start = today - timedelta(days=today.weekday()) + timedelta(days=7 if "next week" in lower else 0)
    category = next((name for name, pattern in categories.items()
                     if re.search(r"\b(?:" + pattern + r")\b", lower)), "")
    if re.search(r"\b(rejected|rejections?|unsuccessful|turned down)\b", lower):
        category = "Rejections"
    upcoming = bool(re.search(r"\b(upcoming|coming up|ahead|next|scheduled|due)\b", lower))
    focus = re.search(r"\b(?:about|regarding|related to|with|for|at|from|mentioning) (.+)", lower)
    term = focus[1] if focus else ""
    term = re.split(r"\b(?:on|next|today|tomorrow|yesterday|last|coming up|upcoming)\b",term)[0].strip()
    if term in {"notes", "me", "interviews", "tasks", "applications"} or (
        day and re.match(r"^(?:january|february|march|april|may|june|july|august|september|october|november|december|\d{4}-)", term)
    ):
        term = ""
    if historical and day and not re.search(r"\b\d{4}\b", lower) and day > today:
        try:
            day = day.replace(year=day.year - 1)
        except ValueError:
            return [], "Which year should I use?"
    if not (term or day or week or category or upcoming or historical):
        term = re.sub(r"^(?:show|find|list|search)(?: me)?(?: my)?(?: notes)?(?: about)?\s*", "", lower)
        if term == lower and lower not in ("all notes","my notes"):
            return [], "Which topic, category or date should I look for?"
        if term in ("all notes","my notes"):
            term = ""
    if historical and not (term or day or week or category):
        return [], "Which creation date or topic should I look up?"
    matched = []
    for row in notes:
        if row["archived"] or category and row["category"] != category:
            continue
        haystack = " ".join((row["body"], row["title"] or "", row["category"])).casefold()
        if term and term.casefold() not in haystack:
            continue
        if historical:
            when = datetime.fromisoformat(row["created"]).date()
        elif day or week or upcoming:
            if not row["scheduled"] or row["status"] != "planned":
                continue
            when = datetime.fromisoformat(row["scheduled"]).astimezone(ZoneInfo(row["zone"])).date()
        else:
            when = None
        if day and day != when:
            continue
        if week and not day and not start <= when < start + timedelta(days=7):
            continue
        if upcoming and not historical and when < today:
            continue
        matched.append((when,row))
    if not matched:
        return [], "I found no matching notes."
    if not historical and (day or week or upcoming):
        matched.sort(key=lambda pair: pair[0])
        summary = "Linked Calendar events"
    else:
        summary = "Notes saved" if historical else "Matching notes"
    return [row["id"] for _,row in matched], f"{summary} · {len(matched)}"
