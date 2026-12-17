import pytest
from fastapi.testclient import TestClient

import main

SAMPLE = (
    "Ahmed will fix the login bug by Friday.\n"
    "Sara will prepare the presentation by Monday.\n"
    "Ali will review the project report by Wednesday."
)


@pytest.fixture
def client():
    c = TestClient(main.app)
    c.post("/api/reset")
    return c


def _extract(client, transcript=SAMPLE):
    r = client.post("/api/extract", json={"transcript": transcript, "meeting_date": "2026-12-03"})
    assert r.status_code == 200, r.text
    return r.json()


def test_root(client):
    assert client.get("/").json()["status"] == "Backend is running."


def test_extract_uses_meeting_date(client):
    data = _extract(client)
    assert data["mode"] == "demo"
    assert [t["due_date"] for t in data["tasks"]] == ["2026-12-04", "2026-12-07", "2026-12-09"]
    assert all(v == [] for v in data["validation"].values())


def test_empty_transcript_rejected(client):
    assert client.post("/api/extract", json={"transcript": "   "}).status_code == 400


def test_full_happy_path(client):
    tid = _extract(client)["tasks"][0]["id"]
    assert client.post(f"/api/tasks/{tid}/approve").status_code == 200
    r = client.post(f"/api/tasks/{tid}/dispatch/trello")   # case-insensitive
    assert r.status_code == 200 and r.json()["tool"] == "Trello"
    export = client.get("/api/export").json()
    assert export == [{
        "task": "Fix the login bug", "assignee": "Ahmed", "due_date": "2026-12-04",
        "priority": "high", "evidence": "Ahmed will fix the login bug by Friday.",
    }]
    events = [e["event"] for e in client.get("/api/audit").json()["log"]]
    assert events[0] == "Dispatched to Trello (simulated)"


def test_cannot_dispatch_unapproved(client):
    tid = _extract(client)["tasks"][0]["id"]
    assert client.post(f"/api/tasks/{tid}/dispatch/Slack").status_code == 400


def test_editing_approved_task_resets_approval(client):
    """Regression: pehle approve -> khaali assignee -> dispatch ho jata tha."""
    tid = _extract(client)["tasks"][0]["id"]
    client.post(f"/api/tasks/{tid}/approve")
    r = client.put(f"/api/tasks/{tid}", json={"assignee": ""}).json()
    assert r["task"]["status"] == "pending"
    assert "'assignee' is empty." in r["validation"]
    assert client.post(f"/api/tasks/{tid}/dispatch/Trello").status_code == 400
    assert client.post(f"/api/tasks/{tid}/approve").status_code == 400


def test_saving_without_changes_keeps_approval(client):
    t = _extract(client)["tasks"][0]
    client.post(f"/api/tasks/{t['id']}/approve")
    r = client.put(f"/api/tasks/{t['id']}", json={k: t[k] for k in ("task", "assignee", "due_date", "priority", "evidence")})
    assert r.json()["task"]["status"] == "approved"
    assert r.json()["changed"] == []


def test_edit_normalizes_priority_and_date(client):
    tid = _extract(client)["tasks"][0]["id"]
    r = client.put(f"/api/tasks/{tid}", json={"priority": "low", "due_date": "next Monday"}).json()
    assert r["task"]["priority"] == "Low"
    assert r["task"]["due_date"] == "2026-12-14"
    assert r["validation"] == []


def test_unparseable_due_date_blocks_approval(client):
    tid = _extract(client, "Ali will refactor the API by end of sprint.")["tasks"][0]["id"]
    r = client.post(f"/api/tasks/{tid}/approve")
    assert r.status_code == 400
    assert "YYYY-MM-DD" in str(r.json())


def test_unknown_task_and_tool(client):
    assert client.post("/api/tasks/nope/approve").status_code == 404
    tid = _extract(client)["tasks"][0]["id"]
    client.post(f"/api/tasks/{tid}/approve")
    assert client.post(f"/api/tasks/{tid}/dispatch/Jira").status_code == 400


def test_cors_header_present(client):
    r = client.get("/api/tasks", headers={"Origin": "http://127.0.0.1:5500"})
    assert r.headers.get("access-control-allow-origin") == "*"
