"""core/transcription.py — audio -> text. Asli Whisper model yahan load nahi hota (fast tests)."""
import os

import pytest

from core import transcription as t


def test_status_when_nothing_installed(monkeypatch):
    monkeypatch.setattr(t, "_whisper_installed", lambda: False)
    monkeypatch.setattr(t, "_openai_ready", lambda: False)
    s = t.status()
    assert s["available"] is False and "faster-whisper" in s["hint"]


def test_status_prefers_local_whisper(monkeypatch):
    monkeypatch.setattr(t, "_whisper_installed", lambda: True)
    monkeypatch.setattr(t, "_openai_ready", lambda: True)
    s = t.status()
    assert s["available"] and "faster-whisper" in s["engine"]


def test_status_falls_back_to_openai(monkeypatch):
    monkeypatch.setattr(t, "_whisper_installed", lambda: False)
    monkeypatch.setattr(t, "_openai_ready", lambda: True)
    assert "OpenAI" in t.status()["engine"]


def test_empty_audio_rejected():
    with pytest.raises(t.TranscriptionError):
        t.transcribe_audio(b"", "x.webm")


def test_no_engine_gives_helpful_error(monkeypatch):
    monkeypatch.setattr(t, "_whisper_installed", lambda: False)
    monkeypatch.setattr(t, "_openai_ready", lambda: False)
    with pytest.raises(t.TranscriptionError, match="faster-whisper"):
        t.transcribe_audio(b"abc", "x.webm")


def test_transcribe_runs_engine_and_cleans_temp_file(monkeypatch):
    seen = {}

    def fake_local(path, language):
        seen["path"], seen["language"] = path, language
        assert os.path.exists(path)
        return {"text": "Ahmed will fix it by Friday.", "engine": "fake", "language": language}

    monkeypatch.setattr(t, "_whisper_installed", lambda: True)
    monkeypatch.setattr(t, "_transcribe_local", fake_local)
    out = t.transcribe_audio(b"RIFFxxxx", "meeting.WAV", "en")
    assert out["text"].startswith("Ahmed")
    assert seen["path"].endswith(".wav") and seen["language"] == "en"
    assert not os.path.exists(seen["path"])           # temp file delete ho gayi


def test_unknown_extension_falls_back_to_webm(monkeypatch):
    seen = {}
    monkeypatch.setattr(t, "_whisper_installed", lambda: True)
    monkeypatch.setattr(t, "_transcribe_local", lambda p, l: seen.setdefault("p", p) and {"text": "hi", "engine": "f", "language": None})
    t.transcribe_audio(b"abc", "evil.exe")
    assert seen["p"].endswith(".webm")


def test_silence_gives_clear_error(monkeypatch):
    monkeypatch.setattr(t, "_whisper_installed", lambda: True)
    monkeypatch.setattr(t, "_transcribe_local", lambda p, l: {"text": "", "engine": "f", "language": None})
    with pytest.raises(t.TranscriptionError, match="awaaz"):
        t.transcribe_audio(b"abc", "x.webm")


@pytest.mark.parametrize("raw, expected", [(None, None), ("", None), ("auto", None), ("EN", "en"), ("ur", "ur"), ("english", None), ("../x", None)])
def test_language_code_is_sanitised(raw, expected):
    assert t._clean_language(raw) == expected


def test_tidy_puts_each_sentence_on_its_own_line():
    assert t._tidy("Hello there.   Ahmed will fix it by Friday! Ok?") == "Hello there.\nAhmed will fix it by Friday!\nOk?"
