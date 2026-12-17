"""Naye endpoints: /api/capabilities, /api/transcribe, audit trail mein task ka naam."""
import pytest
from fastapi.testclient import TestClient

import main
from core import transcription

SAMPLE = "Ahmed will fix the login bug by Friday."


@pytest.fixture
def client():
    c = TestClient(main.app)
    c.post("/api/reset")
    return c


def test_capabilities_shape(client):
    caps = client.get("/api/capabilities").json()
    assert set(caps) == {"ai_extraction", "transcription", "audio_upload_supported"}
    assert "available" in caps["transcription"]


def test_ai_capability_follows_env(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert client.get("/api/capabilities").json()["ai_extraction"] is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert client.get("/api/capabilities").json()["ai_extraction"] is True


needs_multipart = pytest.mark.skipif(not main._MULTIPART_OK, reason="python-multipart not installed")


@needs_multipart
def test_transcribe_returns_text(client, monkeypatch):
    monkeypatch.setattr(
        transcription, "transcribe_audio",
        lambda data, filename, language: {"text": SAMPLE, "engine": "fake", "language": language},
    )
    r = client.post("/api/transcribe", files={"file": ("rec.webm", b"fake-audio", "audio/webm")}, data={"language": "en"})
    assert r.status_code == 200 and r.json()["text"] == SAMPLE and r.json()["language"] == "en"


@needs_multipart
def test_transcribe_without_engine_is_503_with_hint(client, monkeypatch):
    monkeypatch.setattr(transcription, "_whisper_installed", lambda: False)
    monkeypatch.setattr(transcription, "_openai_ready", lambda: False)
    r = client.post("/api/transcribe", files={"file": ("rec.webm", b"fake-audio", "audio/webm")})
    assert r.status_code == 503 and "faster-whisper" in r.json()["detail"]


@needs_multipart
def test_transcribe_rejects_oversized_audio(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_AUDIO_BYTES", 10)
    r = client.post("/api/transcribe", files={"file": ("big.mp3", b"x" * 50, "audio/mpeg")})
    assert r.status_code == 413


def test_audit_log_carries_task_name(client):
    client.post("/api/extract", json={"transcript": SAMPLE, "meeting_date": "2026-12-03"})
    entry = client.get("/api/audit").json()["log"][0]
    assert entry["task"] == "Fix the login bug" and entry["event"].startswith("Extracted")


def test_vtt_transcript_through_the_api(client):
    vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\nAhmed: I will fix the login bug by Friday.\n"
    data = client.post("/api/extract", json={"transcript": vtt, "meeting_date": "2026-12-03"}).json()
    assert [(t["assignee"], t["due_date"]) for t in data["tasks"]] == [("Ahmed", "2026-12-04")]
