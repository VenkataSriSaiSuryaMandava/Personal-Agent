"""Owner-only notes. Calendar projections share the note transaction."""
import calendar
import re
import time
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from aegis.api.auth import deny, read_session_token
from aegis.api.conversation_history import authorize, respond
from aegis.api.workspaces import execute, read_payload
from aegis.schemas.workspaces import WorkspaceRecord, validate_record
from aegis.security.request_storage import public_runtime
from aegis.storage.database import connect
from aegis.storage.note_memory import sync_category
from aegis.api.note_memory import router as memory_router
from aegis.storage.workspaces import RecordConflict

router = APIRouter(prefix="/api/v1/workspaces/notes")
router.include_router(memory_router)
CATEGORIES = {
    "Rejections": r"not moving forward|not selected|another candidate|reject(?:ed|ion)?|declined",
    "Interviews": r"interviews?|screening call|phone screen|technical round",
    "Applications": r"applied|applications?|submitted (?:my )?resume",
    "Tasks": r"pick up|have to|follow up|todo|tasks?|need to|remind me|must",
    "Personal": r"personal|birthday|family|dentist",
}


def category_for(text):
    return next((name for name, pattern in CATEGORIES.items()
                     if re.search(r"\b(?:" + pattern + r")\b", text, re.I)), "General")


def extract(text, today):
    category = category_for(text)
    lower = text.lower()
    days = []
    if "next week" in lower and not any(day.lower() in lower for day in calendar.day_name):
        return category, None, False, False
    for token, offset in [("today", 0), ("tomorrow", 1), ("yesterday", -1)]:
        if re.search(rf"\b{token}\b", lower):
            days.append(today + timedelta(days=offset))
    for count in re.findall(r"\bin (\d{1,3}) days?\b", lower):
        days.append(today + timedelta(days=int(count)))
    for index, name in enumerate(calendar.day_name):
        if re.search(rf"\b{name.lower()}\b", lower):
            delta = (index - today.weekday()) % 7 or 7
            if re.search(rf"\bnext (?:week )?{name.lower()}\b", lower):
                delta = 7 + index - today.weekday()
            days.append(today + timedelta(days=delta))
    for value in re.findall(r"\b\d{4}-\d\d-\d\d\b", text):
        days.append(date.fromisoformat(value))
    history = bool(re.search(r"\b(told|tell|said|wrote|saved|created)\b", lower))
    for month, name in enumerate(calendar.month_name[1:], 1):
        for day, year in re.findall(rf"\b{name.lower()} (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?", lower):
            value = date(int(year or today.year), month, int(day))
            if not year and (value > today if history else value < today):
                value = value.replace(year=value.year + (-1 if history else 1))
            days.append(value)
    ambiguous = history or "?" in text or len(set(days)) != 1 or re.search(
        r"\b(unsure|potential|considering|possible|maybe|might|possibly|tentative\w*|if|could|or|not|cancel\w*|had|was|last|at \d+)\b|\d+:\d+|\d+\s*[ap]m\b", lower)
    intent = category in ("Interviews", "Tasks") or re.search(
        r"\b(appointment|meeting|schedule|birthday|event)\b", lower)
    day = days[0] if len(set(days)) == 1 else None
    if re.search(r"\b(?:next month|next year|after|before|tentative|reschedule\w*|unless|awaiting|would|probably|missed|never|no|unscheduled)\b",lower):
        ambiguous = True
    if re.search(r"\b(?:UTC|GMT|P[SD]T|E[SD]T|C[SD]T|[AP]M|noon|midnight)\b",text,re.I):
        ambiguous = True
    return category, day, history, bool(intent and not ambiguous and day >= today)


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=8000)
    zone: str = Field(max_length=80)
    id: str = Field(default="", max_length=36)
    revision: int = 0
    category: str = Field(default="", max_length=60)
    event: date | None = Field(default=None, strict=False)
    clock: str = Field(default="",pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$|^$")
    pinned: bool = False
    archived: bool = False
    event_revision: int | None = None
    event_status: str | None = Field(
        default=None,
        pattern=r"^(planned|cancelled|completed)$",
    )
    regenerate_title: bool = False
    remove: bool = False
    assist: bool = False
    ask: bool = False


def entities(text):
    names = re.findall(
        r"\b(?:at|with|about|from|for|to|chez)\s+([A-Z][\w.&-]*(?: [A-Z][\w.&-]*){0,3})\b",
        text,
    )
    return list(dict.fromkeys(value for value in names
                              if value.lower() not in [m.lower() for m in calendar.month_name]))[:8]


def note_title(text, category):
    from aegis.services.note_titles import note_title as generate_title
    return generate_title(text, category)


def example(text):
    """Select an immutable example locally. No user-supplied string goes in the RPC."""
    for pattern, code in [
        (r"\b(tell|told|wrote|saved|said|created)\b", "history"),
        (r"\b(agenda|scheduled|upcoming|calendar)\b", "agenda"),
        (r"\b(not (?:moving|going) (?:forward|ahead)|not proceed|passed on|another candidate)\b", "career"),
        (r"\b(screening call|phone screen|recruiter call|technical round)\b", "interview"),
        (r"\b(should|must|need to|have to|todo|pick up)\b", "task"),
    ]:
        if re.search(pattern, text, re.I):
            return code
    return None


def clarify(note):
    if note["scheduled"] or note["archived"] or note["category"] in ("Rejections", "Applications"):
        return False
    text = note["body"]
    return bool(re.search(r"\b(interview|meeting|appointment|next week|schedule|remind|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", text, re.I))


def library(db, owner):
    rows = [dict(row) for row in db.execute("""
        SELECT n.*, w.revision AS event_revision, json_extract(w.payload,'$.scheduled_at') AS scheduled,
               json_extract(w.payload,'$.status') AS status,
               json_extract(w.payload,'$.detail') AS event_detail,
               json_extract(w.payload,'$.title') AS title
        FROM owner_notes n LEFT JOIN workspace_records w
          ON w.id=n.event_id AND w.user_id=n.user_id AND w.workspace='calendar'
        WHERE n.user_id=? ORDER BY pinned DESC, created DESC
    """, (owner,))]
    for row in rows:
        row["entities"] = entities(row["body"])
        row["title"] = row["title"] or note_title(row["body"], row["category"])
        row["clarify"] = clarify(row)
        row["clock"] = ""
        if row["scheduled"] and not (row["event_detail"] or "").startswith("All day · "):
            row["clock"] = datetime.fromisoformat(row["scheduled"]).astimezone(
                ZoneInfo(row["zone"])).strftime("%H:%M")
        del row["event_detail"]
    return rows


def save(owner, item, *, path):
    with connect(path) as db:
        if item is None:
            return library(db, owner)
        db.execute("BEGIN IMMEDIATE")
        try:
            now = datetime.now(ZoneInfo(item.zone))
        except (ZoneInfoNotFoundError, OverflowError):
            raise ValueError() from None
        if not item.text.strip() or (not item.id and (item.event or item.clock)) or (item.clock and not item.event) or item.assist or item.ask:
            raise ValueError()
        identifier = item.id or str(uuid4())
        event = item.event
        if event and not 1901 <= event.year <= 9998:
            raise ValueError()
        category = item.category.strip()
        linked = None
        previous = None
        clock = item.clock
        if item.id:
            row = db.execute("SELECT * FROM owner_notes WHERE id=? AND user_id=? AND revision=?",
                             (identifier, owner, item.revision)).fetchone()
            if not row or not category:
                raise RecordConflict()
            now = now.astimezone(ZoneInfo(row["zone"]))
            if row["event_id"]:
                linked = db.execute("""SELECT * FROM workspace_records
                    WHERE id=? AND workspace='calendar' AND user_id=?""",
                    (row["event_id"], owner)).fetchone()
            if item.event_revision != (linked["revision"] if linked else None):
                raise RecordConflict()
            if linked:
                previous = WorkspaceRecord.model_validate_json(
                    linked["payload"]
                )
                prior_moment = datetime.fromisoformat(
                    previous.scheduled_at
                ).astimezone(now.tzinfo)

                if "event" not in item.model_fields_set:
                    event = prior_moment.date()

                if "clock" not in item.model_fields_set:
                    clock = (
                        ""
                        if previous.detail.startswith("All day · ")
                        else prior_moment.strftime("%H:%M")
                    ) if event else ""

            if item.event_status is not None and (
                not linked or not event or item.remove
            ):
                raise ValueError()

            if item.regenerate_title and (
                not linked or not event or item.remove
            ):
                raise ValueError()

            if linked and (item.remove or not event):
                db.execute(
                    "UPDATE owner_notes SET event_id=NULL WHERE id=?",
                    (identifier,),
                )
                db.execute(
                    "DELETE FROM workspace_records WHERE id=?",
                    (linked["id"],),
                )
            if item.remove:
                db.execute("DELETE FROM owner_notes WHERE id=?", (identifier,))
                return library(db, owner)
            db.execute("""UPDATE owner_notes SET body=?, category=?, pinned=?, archived=?,
                          revision=revision+1 WHERE id=?""",
                       (item.text, category, item.pinned, item.archived, identifier))
        else:
            try:
                category, day, _, confirmed = extract(item.text, now.date())
                event = day if confirmed and 1901 <= day.year <= 9998 else None
            except (ValueError, OverflowError):
                category = category_for(item.text)
                event = None
            duplicate = db.execute("SELECT id FROM owner_notes WHERE user_id=? AND body=? AND substr(created,1,10)=?",
                                   (owner, item.text, now.date().isoformat())).fetchone()
            if duplicate:
                return library(db, owner)
            db.execute("""INSERT INTO owner_notes(id,user_id,original,body,category,created,zone)
                          VALUES (?,?,?,?,?,?,?)""",
                       (identifier, owner, item.text, item.text, category, now.isoformat(), item.zone))
        sync_category(db, owner, identifier, category)
        if event:
            event_id = linked["id"] if linked else str(uuid4())
            scheduled = datetime.combine(event,datetime.min.time(),now.tzinfo)
            description = f"All day · {event} · {now.tzinfo}"
            if clock:
                hour,minute = map(int,clock.split(":"))
                scheduled = scheduled.replace(hour=hour,minute=minute)
                # Require a unique local instant; reject both DST gaps and folds.
                if (scheduled.utcoffset() != scheduled.replace(fold=1).utcoffset()
                        or datetime.fromtimestamp(scheduled.timestamp(),now.tzinfo)!=scheduled):
                    raise ValueError()
                description = f"Timed · {now.tzinfo}"
            if linked:
                previous = WorkspaceRecord.model_validate_json(linked["payload"])
                prior_date = datetime.fromisoformat(previous.scheduled_at).astimezone(now.tzinfo).date()
                prior_moment = datetime.fromisoformat(previous.scheduled_at).astimezone(now.tzinfo)
                prior_clock = "" if previous.detail.startswith("All day · ") else prior_moment.strftime("%H:%M")
                moved = prior_date != event or ("clock" in item.model_fields_set and item.clock != prior_clock)
                if (
                    not moved
                    and item.text == row["body"]
                    and category == row["category"]
                    and item.event_status is None
                    and not item.regenerate_title
                ):
                    return library(db, owner)
            record = validate_record("calendar", WorkspaceRecord(
                title=note_title(item.text, category), status="planned",
                detail=description, reference="Note " + identifier,
                scheduled_at=scheduled.isoformat()))
            stamp = int(time.time())
            if linked:
                updates = {}
                if moved:
                    updates.update(scheduled_at=record.scheduled_at, detail=record.detail)
                automatic_title = note_title(
                    row["body"], row["category"]
                )
                legacy_title = " ".join(
                    row["body"].split()
                )[:160]

                changed = (
                    item.text != row["body"]
                    or category != row["category"]
                )

                if item.regenerate_title or (
                    changed
                    and previous.title in (
                        automatic_title, legacy_title
                    )
                ):
                    if previous.title != record.title:
                        updates["title"] = record.title

                if item.event_status is not None:
                    if item.event_status != previous.status:
                        updates["status"] = item.event_status

                if not updates:
                    return library(db, owner)

                revised = validate_record(
                    "calendar",
                    previous.model_copy(update=updates),
                )
                db.execute("""UPDATE workspace_records SET payload=?,revision=revision+1,updated_at=?
                              WHERE id=?""", (revised.model_dump_json(), stamp, event_id))
                return library(db, owner)
            db.execute("""INSERT INTO workspace_records(id,user_id,workspace,payload,created_at,updated_at)
                          VALUES (?,?,'calendar',?,?,?)""",
                       (event_id, owner, record.model_dump_json(), stamp, stamp))
            db.execute("UPDATE owner_notes SET event_id=? WHERE id=?", (event_id, identifier))
        return library(db, owner)


@router.api_route("", methods=["GET", "POST"])
async def notes(request: Request, owner: int = Depends(authorize)):
    if public_runtime() or owner != 1:
        deny(403, "Owner only")
    item = await read_payload(request, Capture) if request.method == "POST" else None
    label = None
    if item and item.assist:
        if item.model_fields_set - {"text", "zone", "assist","ask"} or owner != 1:
            deny(422, "Invalid intent check")
        from aegis.api import auth
        from aegis.security.gateway import GatewayDenied, ProviderUnavailable
        from aegis.security.rate_limit import RateLimitExceeded
        from aegis.services.gemini_notes import interpret

        code = example(item.text)
        if not code and not item.ask:
            return respond({"intent": None})
        token = read_session_token(request)

        def recheck():
            if public_runtime() or auth.service.authenticate(token) != owner:
                raise GatewayDenied("Owner session expired")

        try:
            if code:
                label = await run_in_threadpool(interpret, code, recheck)
        except (GatewayDenied, ProviderUnavailable, RateLimitExceeded):
            label = None
        if not item.ask:
            return respond({"intent": label})
    if item and item.ask:
        if item.model_fields_set - {"text","zone","ask","assist"}:
            deny(422, "Unexpected search fields")
        from aegis.services.note_search import question_result
        rows = await run_in_threadpool(execute, save, owner, None)
        try:
            today = datetime.now(ZoneInfo(item.zone)).date()
        except (ZoneInfoNotFoundError, ValueError, OverflowError):
            deny(422, "Invalid time zone")
        ids, summary = question_result(item.text, rows, today, extract, CATEGORIES, label)
        return respond({"ids": ids, "summary": summary, "intent": label})
    if item and not item.id and (
        item.remove or item.archived or item.pinned
        or item.revision or item.event_status
        or item.regenerate_title
    ):
        deny(422, "Invalid capture")
    return respond({"notes": await run_in_threadpool(execute, save, owner, item)})
