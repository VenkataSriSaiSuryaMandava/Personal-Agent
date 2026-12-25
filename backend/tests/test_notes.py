from datetime import date

import pytest

from aegis.api.notes import Capture, extract, save
from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage.workspaces import RecordConflict


def test_notes(tmp_path):
    path = tmp_path / "private" / "synthetic.db"
    initialize_database(path)
    with connect(path) as db:
        db.execute("INSERT INTO users VALUES (1,'synthetic','dummy',1,1)")
    capture = Capture(text="Interview with Example tomorrow", zone="America/Los_Angeles")
    note, = save(1, capture, path=path)
    assert note["category"] == "Interviews" and note["scheduled"]
    initialize_database(path)
    assert save(1, capture, path=path) == [note]
    assert save(2, None, path=path) == []
    change = Capture(text="Edited", zone="UTC", id=note["id"], revision=1,
                     event_revision=1, category="Personal", event="2027-01-04")
    edited, = save(1, change, path=path)
    assert edited["original"] == capture.text
    with pytest.raises(RecordConflict):
        save(1, change, path=path)
    assert not save(1, change.model_copy(update={"revision":2,"event_revision":2,"remove":True}), path=path)
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM workspace_records").fetchone()[0] == 0


@pytest.mark.parametrize("text,day,confirmed", [
    ("Interview on January 4th", date(2027,1,4), True),
    ("Maybe an interview tomorrow", date(2026,12,25), False),
    ("Meeting Monday", date(2026,12,28), True),
    ("Meeting tomorrow or Monday", None, False),
    ("What did I tell you on April 7th?", date(2026,4,7), False),
])
def test_dates(text,day,confirmed):
    _, extracted, _, scheduled = extract(text,date(2026,12,24))
    assert (extracted,scheduled)==(day,confirmed)


def test_notes_access(authenticated_environment, monkeypatch):
    from fastapi.testclient import TestClient
    from aegis.main import app

    url = "/api/v1/workspaces/notes"
    client = authenticated_environment[0]
    assert TestClient(app).get(url).status_code in (401, 403)
    response = client.post(url, json={"text": "Synthetic task tomorrow", "zone": "UTC"})
    assert response.status_code == 200
    assert client.get(url).json()["notes"][0]["body"] == "Synthetic task tomorrow"
    monkeypatch.setattr("aegis.api.notes.public_runtime", lambda: True)
    assert client.get(url).status_code == 403
    assert client.post(url, json={"text":"guest","zone":"UTC"}).status_code == 403


def test_notes_grounded_retrieval(authenticated_environment,monkeypatch):
    from aegis.services import gemini_notes
    client=authenticated_environment[0]
    url="/api/v1/workspaces/notes"
    def ask(text, **extra):
        answer=client.post(url,json={"text":text,"zone":"UTC","ask":True,**extra})
        assert answer.status_code==200
        return answer.json()
    def store(text):
        result=client.post(url,json={"text":text,"zone":"UTC"})
        assert result.status_code==200
        return next(n for n in result.json()["notes"] if n["body"]==text)
    a=store("I have an interview with Example on January 4th.")
    b=store("My application to Sample was rejected.")
    assert a["entities"] == ["Example"]
    assert ask("What should I do on January 4th?")["ids"] == [a["id"]]
    assert set(ask("What did I tell you today?")["ids"])=={a["id"],b["id"]}
    assert ask("What interviews are coming up?")["ids"]==[a["id"]]
    assert ask("Which applications were rejected?")["ids"]==[b["id"]]
    assert ask("Show my notes about Example.")["ids"]==[a["id"]]
    assert not ask("What do I have on June 31?")["ids"]
    assert not ask("Show my notes about Missing.")["ids"]
    assert not store("Maybe an interview on Saturday or Sunday")["scheduled"]
    assert not store("Interview next week")["scheduled"]
    calls=[]
    def classify(code,recheck):
        recheck()
        calls.append(code)
        return "CREATED"
    monkeypatch.setattr(gemini_notes,"interpret",classify)
    assert ask("What did I tell you about Example today?",assist=True)["ids"]==[a["id"]]
    assert calls==["history"]
    assert len(client.get(url).json()["notes"])==4


def test_calendar_round_trip(tmp_path):
    from aegis.storage.workspaces import update_record, delete_record
    from aegis.schemas.workspaces import WorkspaceRecord
    path=tmp_path/"private"/"calendar.db"
    initialize_database(path)
    with connect(path) as db:
        db.execute("INSERT INTO users VALUES (1,'synthetic','dummy',1,1)")
    row,=save(1,Capture(text="Interview tomorrow",zone="America/New_York"),path=path)
    with connect(path) as db:
        event=WorkspaceRecord.model_validate_json(
            db.execute("SELECT payload FROM workspace_records WHERE id=?", (row["event_id"],)).fetchone()[0])
    changed=event.model_copy(update={"title":"Edited on Calendar","scheduled_at":"2028-01-04T05:00:00+00:00"})
    revised=update_record(1,"calendar",row["event_id"],changed,1,path=path)
    assert "2028-01-04" in revised["detail"]
    row,=save(1,None,path=path)
    assert row["title"]=="Edited on Calendar" and row["event_revision"]==2
    delete_record(1,"calendar",row["event_id"],2,path=path)
    row,=save(1,None,path=path)
    assert row["event_id"] is None and not row["scheduled"]


def test_generated_titles_and_clock(tmp_path):
    path = tmp_path / "private" / "titles.db"
    initialize_database(path)
    with connect(path) as db:
        db.execute("INSERT INTO users VALUES (1,'synthetic','dummy',1,1)")
    row, = save(1, Capture(text="I have an interview with Example tomorrow", zone="UTC"), path=path)
    assert row["title"] == "Example Interview"
    edit = Capture(text=row["body"], zone="UTC", id=row["id"], revision=row["revision"],
                   event_revision=row["event_revision"], category=row["category"], event="2028-01-04", clock="10:30")
    row, = save(1, edit, path=path)
    assert row["clock"] == "10:30"
    edit = Capture(text="Interview with Sample", zone="UTC", id=row["id"], revision=row["revision"],
                   event_revision=row["event_revision"], category=row["category"], event="2028-01-05")
    row, = save(1, edit, path=path)
    assert row["clock"] == "10:30" and row["title"] == "Sample Interview"
    assert row["original"] == "I have an interview with Example tomorrow"


def test_calendar_title_and_status_lifecycle(tmp_path):
    path = tmp_path / "private" / "title-lifecycle.db"
    initialize_database(path)

    with connect(path) as db:
        db.execute(
            "INSERT INTO users VALUES (1,'synthetic','dummy',1,1)"
        )

    text = "Interview with Example tomorrow"

    row, = save(
        1, Capture(text=text, zone="UTC"), path=path
    )

    event_id = row["event_id"]
    scheduled = row["scheduled"]

    assert event_id
    assert scheduled
    assert len(row["title"].split()) <= 3

    def update(note, **changes):
        data = {
            "text": note["body"],
            "zone": note["zone"],
            "id": note["id"],
            "revision": note["revision"],
            "event_revision": note["event_revision"],
            "category": note["category"],
            "pinned": bool(note["pinned"]),
            "archived": bool(note["archived"]),
        }

        data.update(changes)

        return save(
            1, Capture(**data), path=path
        )[0]

    pinned = update(row, pinned=True)

    assert pinned["event_id"] == event_id
    assert pinned["scheduled"] == scheduled

    cancelled = update(
        pinned, event_status="cancelled"
    )

    assert cancelled["status"] == "cancelled"
    assert cancelled["event_id"] == event_id
    assert cancelled["scheduled"] == scheduled

    restored = update(
        cancelled, event_status="planned"
    )

    assert restored["status"] == "planned"
    assert restored["event_id"] == event_id

    regenerated = update(
        restored, regenerate_title=True
    )

    assert regenerated["event_id"] == event_id
    assert regenerated["scheduled"] == scheduled
    assert regenerated["original"] == text
    assert len(regenerated["title"].split()) <= 3

    with connect(path) as db:
        assert db.execute(
            "SELECT count(*) FROM workspace_records"
        ).fetchone()[0] == 1
