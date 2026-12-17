"""
========================================================================
transcription.py — AUDIO -> TEXT (speech-to-text)
========================================================================
Browser audio ko text nahi bana sakta (live Chrome mic ke ilawa), isliye
recorded/uploaded audio backend par aati hai aur yahan text banti hai.

Engines (is order mein try hote hain):
  1. faster-whisper  -> LOCAL aur FREE. `pip install faster-whisper`
                        (pehli dafa model download hota hai, phir offline chalta hai)
  2. OpenAI Whisper API -> agar OPENAI_API_KEY set ho (paid)

Agar dono available na hon to saaf error message milta hai — baaqi app
(paste / live mic / file upload) phir bhi chalti rehti hai.

Environment variables (sab optional):
  WHISPER_MODEL         tiny | base (default) | small | medium
  OPENAI_TRANSCRIBE_MODEL   default: whisper-1
========================================================================
"""

from __future__ import annotations

import importlib.util
import os
import re
import tempfile
import threading
from typing import Optional


class TranscriptionError(Exception):
    """User ko dikhane laayak error message."""


_ALLOWED_SUFFIXES = {
    ".webm", ".ogg", ".oga", ".opus", ".mp3", ".wav", ".m4a", ".mp4", ".aac", ".flac", ".mpeg", ".mpga",
}

_model = None
_model_name = None
_model_lock = threading.Lock()


def _whisper_installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _openai_ready() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY")) and importlib.util.find_spec("openai") is not None


def status() -> dict:
    """Frontend ko batata hai k transcription available hai ya nahi (GET /api/capabilities)."""
    if _whisper_installed():
        return {
            "available": True,
            "engine": "faster-whisper (local, free)",
            "model": os.environ.get("WHISPER_MODEL", "base"),
        }
    if _openai_ready():
        return {
            "available": True,
            "engine": "OpenAI Whisper API",
            "model": os.environ.get("OPENAI_TRANSCRIBE_MODEL", "whisper-1"),
        }
    return {
        "available": False,
        "engine": None,
        "model": None,
        "hint": (
            "Audio transcription ke liye backend mein `pip install faster-whisper` chalao "
            "(free, local) ya OPENAI_API_KEY set karo. Live mic aur transcript-file upload "
            "iske baghair bhi chalte hain."
        ),
    }


def _clean_language(language: Optional[str]) -> Optional[str]:
    if not language:
        return None
    language = language.strip().lower()
    if language in ("", "auto"):
        return None
    return language if re.fullmatch(r"[a-z]{2,3}", language) else None


def _tidy(text: str) -> str:
    """Har sentence ke baad nayi line, taake transcript box mein parhna aasan ho."""
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"([.!?])\s+", r"\1\n", text)


def _get_model():
    global _model, _model_name
    wanted = os.environ.get("WHISPER_MODEL", "base")
    with _model_lock:
        if _model is None or _model_name != wanted:
            from faster_whisper import WhisperModel

            _model = WhisperModel(wanted, device="cpu", compute_type="int8")
            _model_name = wanted
        return _model


def _transcribe_local(path: str, language: Optional[str]) -> dict:
    try:
        model = _get_model()
        segments, info = model.transcribe(path, language=language, beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
    except Exception as exc:  # model download, decoding, etc.
        raise TranscriptionError(
            f"Local transcription failed: {exc}. "
            "(Pehli dafa model download ke liye internet chahiye.)"
        ) from exc
    return {
        "text": _tidy(text),
        "engine": "faster-whisper",
        "language": getattr(info, "language", None),
    }


def _transcribe_openai(path: str, language: Optional[str]) -> dict:
    try:
        from openai import OpenAI

        base_url = os.environ.get("OPENAI_BASE_URL")
        client = (
            OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=base_url)
            if base_url else OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        )
        kwargs = {"model": os.environ.get("OPENAI_TRANSCRIBE_MODEL", "whisper-1")}
        if language:
            kwargs["language"] = language
        with open(path, "rb") as audio_file:
            result = client.audio.transcriptions.create(file=audio_file, **kwargs)
        text = (getattr(result, "text", "") or "").strip()
    except Exception as exc:
        raise TranscriptionError(f"OpenAI transcription failed: {exc}") from exc
    return {"text": _tidy(text), "engine": "openai-whisper", "language": language}


def transcribe_audio(data: bytes, filename: str = "", language: Optional[str] = None) -> dict:
    """
    Audio bytes ko text mein badalta hai.
    Returns: {"text": "...", "engine": "...", "language": "en"}
    """
    if not data:
        raise TranscriptionError("Audio file khaali hai.")

    suffix = os.path.splitext(filename or "")[1].lower()
    if suffix not in _ALLOWED_SUFFIXES:
        suffix = ".webm"          # browser recording ka default format

    lang = _clean_language(language)

    if _whisper_installed():
        runner = _transcribe_local
    elif _openai_ready():
        runner = _transcribe_openai
    else:
        raise TranscriptionError(status()["hint"])

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        result = runner(tmp_path, lang)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    if not result["text"]:
        raise TranscriptionError(
            "Audio mein koi bolti hui awaaz nahi mili. Mic ke qareeb bolo aur dobara try karo."
        )
    return result
