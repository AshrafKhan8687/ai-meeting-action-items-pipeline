"""
========================================================================
main.py — BACKEND SERVER (FastAPI)
========================================================================
Yeh asli "backend" hai. Isme koi UI/HTML nahi hai — yeh sirf API
endpoints deta hai (URLs jinhe frontend ka JavaScript call karta hai).

Frontend (HTML/CSS/JS, Live Server par) in URLs ko "fetch()" se call
karega, jawab mein JSON milega, aur JS us JSON se screen update karega.
Backend aur Frontend do ALAG programs hain, do ALAG terminals mein
chalte hain, sirf HTTP requests ke zariye baat karte hain — yehi asli
"backend/frontend separation" hai.

RUN KARNE KA TAREEQA: run_backend.bat (Windows) ya run_backend.sh (macOS/Linux)
ya manual:
    cd backend
    python -m pip install -r requirements.txt
    python -m uvicorn main:app --reload --port 8000

Phir backend yahan available hoga:  http://127.0.0.1:8000
Swagger docs (sab endpoints dekhne ke liye):  http://127.0.0.1:8000/docs
========================================================================
"""

from __future__ import annotations

import importlib.util
import os
from typing import List, Optional
from datetime import date, datetime

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from core import transcription
from core.extraction import extract_tasks, normalize_deadline, Task
from core.validation import validate_task
from core.integrations import DISPATCHERS


app = FastAPI(title="AI Meeting-to-Action-Items Pipeline — Backend")

# ==========================================================================
# CORS — YEH ZAROORI HAI
# ==========================================================================
# Frontend (Live Server, e.g. http://127.0.0.1:5500) aur Backend
# (http://127.0.0.1:8000) do ALAG "origins" hain. Default mein browser
# security (CORS) alag origin se API call block kar deta hai.
# Yeh middleware backend ko batata hai: "har origin se request allow karo"
# (university prototype ke liye theek hai; real product mein origin
# specific rakhte hain).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================================================
# "DATABASE" — abhi ke liye sirf memory mein (server band = data gaya)
# ==========================================================================
# Real project mein yeh ek SQL/NoSQL database hoti. University prototype
# ke liye Python list hi kaafi hai — poori simplicity ke liye.

TASKS: List[Task] = []
AUDIT_LOG: List[dict] = []
LAST_EXTRACTION_MODE: Optional[str] = None
MEETING_DATE: Optional[date] = None   # relative dates ("Friday") isi date se resolve hoti hain
MAX_AUDIO_BYTES = 25 * 1024 * 1024    # 25 MB


def log_event(task_id: str, event: str) -> None:
    task = next((t for t in TASKS if t.id == task_id), None)
    AUDIT_LOG.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "task_id": task_id,
        "task": task.task if task else "",
        "event": event,
    })


def find_task(task_id: str) -> Task:
    for t in TASKS:
        if t.id == task_id:
            return t
    raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")


# ==========================================================================
# REQUEST/RESPONSE SHAPES (Pydantic models)
# ==========================================================================
# Yeh batata hai frontend se kaisi JSON body aani chahiye, aur FastAPI
# khud-ba-khud validate kar deta hai (agar field missing/galat type ho to
# error return karta hai — is se hum apna validation code kam likhte hain).

class ExtractRequest(BaseModel):
    transcript: str = Field(..., max_length=100_000)
    use_ai: bool = False
    # Meeting kis din hui thi? "Friday" isi din ke hisaab se resolve hota hai.
    # Na bhejo to aaj ki date use hoti hai.
    meeting_date: Optional[date] = None


class TaskUpdateRequest(BaseModel):
    task: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[str] = None
    priority: Optional[str] = None
    evidence: Optional[str] = None


# ==========================================================================
# INFO + AUDIO -> TEXT
# ==========================================================================
# File upload ke liye `python-multipart` package chahiye. Agar install nahi hai
# to baaqi backend phir bhi chalta hai, bas audio endpoint saaf error deta hai.
_MULTIPART_OK = (
    importlib.util.find_spec("python_multipart") is not None
    or importlib.util.find_spec("multipart") is not None
)


@app.get("/api/capabilities")
def api_capabilities():
    """Frontend isko call karke dikhata hai k kaun si features available hain."""
    return {
        "ai_extraction": bool(os.environ.get("OPENAI_API_KEY")),
        "transcription": transcription.status(),
        "audio_upload_supported": _MULTIPART_OK,
    }


if _MULTIPART_OK:

    @app.post("/api/transcribe")
    def api_transcribe(file: UploadFile = File(...), language: Optional[str] = Form(None)):
        """
        Recorded / uploaded audio ko text mein badalta hai (Whisper).
        Frontend result ko transcript box mein daal deta hai; phir normal
        "Extract Action Items" chalta hai.
        """
        data = file.file.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio file 25 MB se badi hai.")
        try:
            return transcription.transcribe_audio(data, file.filename or "", language)
        except transcription.TranscriptionError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

else:

    @app.post("/api/transcribe")
    def api_transcribe_unavailable():
        raise HTTPException(
            status_code=503,
            detail="Audio upload ke liye `python -m pip install python-multipart` chalao aur backend restart karo.",
        )


# ==========================================================================
# ENDPOINTS — STEP 1: EXTRACT
# ==========================================================================

@app.post("/api/extract")
def api_extract(body: ExtractRequest):
    """
    Frontend ka "Extract Action Items" button isko call karta hai.
    Transcript andar aata hai -> core/extraction.py se tasks nikalte hain
    -> TASKS list ko replace karte hain -> audit log reset karte hain.
    """
    global TASKS, LAST_EXTRACTION_MODE, MEETING_DATE

    if not body.transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript is empty.")

    MEETING_DATE = body.meeting_date
    new_tasks, mode_used, notice = extract_tasks(
        body.transcript, prefer_ai=body.use_ai, reference_date=MEETING_DATE
    )
    TASKS = new_tasks
    LAST_EXTRACTION_MODE = mode_used
    AUDIT_LOG.clear()
    for t in TASKS:
        log_event(t.id, f"Extracted ({mode_used} mode)")

    return {
        "mode": mode_used,
        "notice": notice,
        "tasks": [t.to_dict() for t in TASKS],
        "validation": {t.id: validate_task(t) for t in TASKS},
    }


# ==========================================================================
# ENDPOINTS — STEP 2: LIST / EDIT / APPROVE / REJECT
# ==========================================================================

@app.get("/api/tasks")
def api_list_tasks():
    """Frontend page load hote hi (ya refresh par) yeh call karke current tasks leta hai."""
    return {
        "mode": LAST_EXTRACTION_MODE,
        "tasks": [t.to_dict() for t in TASKS],
        "validation": {t.id: validate_task(t) for t in TASKS},
    }


@app.put("/api/tasks/{task_id}")
def api_update_task(task_id: str, body: TaskUpdateRequest):
    """
    User ne card mein koi field edit ki aur 'Save' dabaya -> yahan aata hai.

    IMPORTANT: agar APPROVED task edit ho jaye, to wo wapas "pending" ho jata
    hai — warna koi approve karne ke BAAD task khaali/galat kar ke bina
    review ke Trello tak bhej sakta tha (pehle yeh bug tha).
    """
    task = find_task(task_id)

    updates = {}
    if body.task is not None:
        updates["task"] = body.task.strip()
    if body.assignee is not None:
        updates["assignee"] = body.assignee.strip()
    if body.due_date is not None:
        # User "Friday" type kare to bhi ISO mein badal do.
        updates["due_date"] = normalize_deadline(body.due_date, MEETING_DATE)
    if body.priority is not None:
        # "high" / "HIGH" -> "High"
        p = body.priority.strip().title()
        updates["priority"] = p
    if body.evidence is not None:
        updates["evidence"] = body.evidence.strip()

    changed = [k for k, v in updates.items() if getattr(task, k) != v]
    for k in changed:
        setattr(task, k, updates[k])

    if changed:
        event = "Edited (" + ", ".join(changed) + ")"
        if task.status == "approved":
            task.status = "pending"
            event += " — approval reset, needs re-approval"
        log_event(task.id, event)

    return {"task": task.to_dict(), "validation": validate_task(task), "changed": changed}


@app.post("/api/tasks/{task_id}/approve")
def api_approve_task(task_id: str):
    """
    Human-in-the-loop approval. Agar validation fail ho rahi ho to
    approve HONE HI NAHI DETE (400 error wapas karte hain) — isi tarah
    koi adhoora task kabhi external tool tak nahi pahunch sakta.
    """
    task = find_task(task_id)
    problems = validate_task(task)
    if problems:
        raise HTTPException(status_code=400, detail={"message": "Cannot approve, validation failed.", "problems": problems})

    task.status = "approved"
    log_event(task.id, "Approved")
    return {"task": task.to_dict()}


@app.post("/api/tasks/{task_id}/reject")
def api_reject_task(task_id: str):
    task = find_task(task_id)
    task.status = "rejected"
    log_event(task.id, "Rejected")
    return {"task": task.to_dict()}


# ==========================================================================
# ENDPOINTS — STEP 4: DISPATCH (mocked Trello/Notion/Slack)
# ==========================================================================

@app.post("/api/tasks/{task_id}/dispatch/{tool}")
def api_dispatch_task(task_id: str, tool: str):
    """
    Sirf APPROVED tasks dispatch ho sakte hain — yeh check yahan backend
    mein hai, sirf frontend UI mein nahi, taake koi direct API call se
    bhi rule na tod sake. Real internet call NAHI hoti — DISPATCHERS
    dictionary se fake response milta hai (core/integrations.py).
    """
    task = find_task(task_id)

    if task.status != "approved":
        raise HTTPException(status_code=400, detail="Only approved tasks can be dispatched.")

    # Defense in depth: approve ke baad bhi dobara check.
    problems = validate_task(task)
    if problems:
        raise HTTPException(status_code=400, detail={"message": "Task is invalid.", "problems": problems})

    # "trello" / "TRELLO" bhi chalega
    tool = next((name for name in DISPATCHERS if name.lower() == tool.lower()), tool)
    if tool not in DISPATCHERS:
        raise HTTPException(status_code=400, detail=f"Unknown tool '{tool}'. Use Trello, Notion, or Slack.")

    result = DISPATCHERS[tool](task)
    if tool not in task.dispatched_to:
        task.dispatched_to.append(tool)
    log_event(task.id, f"Dispatched to {tool} (simulated)")
    return result


# ==========================================================================
# ENDPOINTS — STEP 5: AUDIT TRAIL + RESET
# ==========================================================================

@app.get("/api/export")
def api_export():
    """
    Final "strict JSON schema" output (slide 6) — sirf APPROVED tasks, sirf
    woh 5 fields, priority lowercase. Yeh woh JSON hai jo asli tools ko jata.
    """
    return [t.to_json_dict() for t in TASKS if t.status == "approved"]


@app.get("/api/audit")
def api_audit_log():
    return {"log": list(reversed(AUDIT_LOG))}


@app.post("/api/reset")
def api_reset():
    """Poori session reset — demo dobara se shuru karne ke liye."""
    global TASKS, LAST_EXTRACTION_MODE, MEETING_DATE
    TASKS = []
    AUDIT_LOG.clear()
    LAST_EXTRACTION_MODE = None
    MEETING_DATE = None
    return {"status": "reset"}


@app.get("/")
def root():
    """Sirf isliye taake backend URL kholne par kuch dikhe (test ke liye)."""
    return {
        "status": "Backend is running.",
        "docs": "/docs",
        "note": "Open the frontend/index.html separately (e.g. via Live Server) to use the app.",
    }
