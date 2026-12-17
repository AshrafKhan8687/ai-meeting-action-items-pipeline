# AI Meeting-to-Action-Items Pipeline for SMBs

Meeting (live mic, audio recording / file, ya transcript text / VTT) se **action items** nikalta hai
(task, assignee, due date, priority, evidence), insaan se **approve** karwata hai, aur phir
Trello / Notion / Slack ko bhejta hai (**simulated**).

Backend aur frontend **alag programs** hain — Streamlit nahi. Dono sirf HTTP + JSON se baat karte hain.

---

## 1. FILE MAP — kaunsi file kahan hai aur kya karti hai

```
meeting-pipeline/
│
├── backend/                         ◄── BACKEND (Python / FastAPI) — sirf logic, koi UI nahi
│   ├── main.py                        API ka darwaza: saare endpoints (/api/extract, approve, dispatch…)
│   ├── core/
│   │   ├── extraction.py              DIMAAGH: transcript parse -> tasks nikalna -> ISO dates (+ optional AI)
│   │   ├── transcription.py           AUDIO -> TEXT (Whisper). Optional
│   │   ├── validation.py              Approve se pehle check: fields poori? date YYYY-MM-DD? priority sahi?
│   │   ├── integrations.py            Trello / Notion / Slack ke NAKLI (simulated) jawab
│   │   └── __init__.py                khaali file (core ko package banati hai — zaroori)
│   ├── tests/                         pytest tests (automatic checking)
│   ├── requirements.txt               zaroori packages
│   ├── requirements-audio.txt         OPTIONAL: audio ke liye faster-whisper
│   └── requirements-dev.txt           tests ke liye (pytest, httpx)
│
├── frontend/                        ◄── FRONTEND (HTML/CSS/JS) — sirf screen, koi Python nahi
│   ├── index.html                     page ka dhaancha (tabs, boxes, buttons)
│   ├── style.css                      sajawat (rang, layout)
│   └── script.js                      button click -> backend ko fetch() -> jawab screen par
│                                      (live mic aur audio recording bhi yahin se hoti hai)
│
├── samples/                         test transcripts (.txt, .vtt) + READ_THIS_ALOUD.txt   [agar maujood ho]
├── .vscode/                         VS Code: Run tasks, F5 debug, Live Server ki settings
├── run_backend.bat / .sh            backend ek click mein (venv + install + start)
├── install_audio.bat / .sh          OPTIONAL: audio feature install
└── README.md                        yeh file
```

**Seedha rule:**
- Screen par kuch **dikhana / badalna** hai (rang, button, naya tab) → `frontend/` ki file.
- **Soch / hisaab / check / data** (task nikalna, date, validation, approve ka rule) → `backend/` ki file.
- Naya **API endpoint** → `backend/main.py`. Task nikalne ka **tareeqa** → `backend/core/extraction.py`.

### Ek request ka safar (kaun si file kab chalti hai)
```
Aap "Extract" dabate ho
  └─ frontend/script.js        runExtract()  ──fetch POST /api/extract──►
       └─ backend/main.py       api_extract()
            ├─ core/extraction.py   parse_transcript() -> rules -> normalize_deadline()
            ├─ core/validation.py   har task ka check
            └─ jawab (JSON)  ──►  frontend/script.js  renderTasks() -> cards screen par
Approve / Dispatch bhi isi tarah: script.js -> main.py -> (validation.py / integrations.py)
```

---

## 2. Chalane ka tareeqa

### Sab se aasan (Windows)
1. `run_backend.bat` par double-click. Pehli dafa venv banata + packages install karta hai. **Yeh window band mat karna.**
2. VS Code mein `frontend/index.html` → right-click → **Open with Live Server**.
3. Upar green pill **"Backend connected ✓"** dikhni chahiye.

macOS / Linux: `./run_backend.sh`

### VS Code se (recommended)
1. **File → Open Folder** → poora `meeting-pipeline` folder (sirf `backend` nahi).
2. **Terminal → Run Task… → "Setup: create venv + install packages"** (ek dafa).
3. **Run Task → "Run backend + frontend"** — backend `:8000` aur frontend `:5500` dono chal jate hain.
4. Browser: `http://127.0.0.1:5500`. Debug ke liye **F5**. Tests: **Run Task → "Run tests"**.

### Manual (terminal)
```powershell
cd backend
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn main:app --reload --port 8000
```
Swagger docs (saare endpoints): `http://127.0.0.1:8000/docs`

---

## 3. Input ke 4 tareeqe (Step 1 ke tabs)

| Tab | Kya karta hai | Kya chahiye |
|---|---|---|
| 📝 **Paste text** | Transcript paste karo / "Load sample" | Kuch nahi |
| 🎤 **Live mic** | Browser live sunkar text likhta hai (Zoom/Meet call ke dauran mic + speakers on) | **Chrome ya Edge**, internet, mic permission |
| 🎙️ **Audio record / upload** | Recording / audio file (mp3, wav, m4a, webm…) -> text (Whisper) | `install_audio.bat` ya `OPENAI_API_KEY` |
| 📄 **Transcript file** | Zoom / Meet / Teams ki `.vtt`, `.srt`, `.txt` upload | Kuch nahi |

Text neeche transcript box mein aata hai (edit kar sakte ho). Phir **Extract Action Items** (ya `Ctrl+Enter`).
**Meeting date** field se "Friday" jaisi deadlines ISO date (`2026-12-04`) banti hain.

### Audio feature (optional)
```powershell
install_audio.bat
```
Pehli dafa ~150 MB model download hota hai (internet chahiye), phir offline.
**Agar `faster-whisper` install na ho** (naye Python — jaise 3.14 — par aksar hota hai):
- Python 3.11 / 3.12 se venv banao (`py -3.12 -m venv .venv`), **ya**
- `OPENAI_API_KEY` set karo — phir OpenAI Whisper use hota hai.

Baaqi sab features iske baghair chalte hain. Audio tab ke upar banner batata hai k engine ready hai ya nahi.

---

## 4. Demo ka tareeqa (teacher ke saamne)
1. **Paste** → "Load sample" → **Extract**: 3 tasks, ISO dates.
2. Koi field khaali / galat date karo → **Approve disabled** (validation).
3. Approve → neeche JSON → **Send to Trello / Notion / Slack** (simulated) → audit trail.
4. Approved task edit karo → status wapas **pending** (dobara approval chahiye).
5. **Live mic** → `samples/READ_THIS_ALOUD.txt` bolo → Stop → Extract.
6. **Transcript file** → `.vtt` upload.
7. **Export approved (JSON)** — sirf approved tasks, strict schema.

---

## 5. Endpoints (frontend yahi call karta hai)

| Kaam | Endpoint |
|---|---|
| Features available? | `GET /api/capabilities` |
| Audio -> text | `POST /api/transcribe` (multipart) |
| Extract | `POST /api/extract` |
| Tasks + validation | `GET /api/tasks` |
| Edit | `PUT /api/tasks/{id}` |
| Approve / Reject | `POST /api/tasks/{id}/approve` , `/reject` |
| Dispatch (mock) | `POST /api/tasks/{id}/dispatch/{Trello\|Notion\|Slack}` |
| Final export (approved only) | `GET /api/export` |
| Audit / Reset | `GET /api/audit` , `POST /api/reset` |

---

## 6. Slides ke mutabiq mapping (viva)

| Slide requirement | Code mein kahan |
|---|---|
| Ingestion (Zoom/Meet) | Live mic, audio upload, `.vtt/.srt` upload, paste |
| Speaker-turn segmentation | `parse_transcript()` — speaker labels, timestamps, VTT/SRT |
| Candidate detection | `_COMMIT_RE`, `_ADDRESSEE_RE`, `_REQUEST_RE` |
| AI extraction | `extract_tasks_demo()` (rules) / `extract_tasks_ai()` (LLM, optional) |
| ISO date normalization | `normalize_deadline()` — "Friday" -> `2026-12-04` |
| Strict JSON schema | `Task.to_json_dict()` + `validation.py` (priority lowercase, ISO date) |
| Human review | Task cards + approve / reject / edit endpoints |
| MCP-style dispatch | `integrations.py` (simulated, clearly labeled) |
| Audit trail | `/api/audit` + Step 5 |

**Honest limits:** Trello/Notion/Slack **simulated**; data **memory** mein (restart par jata hai);
demo mode **English** ke liye rule-based (asli AI = `OPENAI_API_KEY`); live mic meeting se
"connect" nahi hota, sirf mic/speakers se sunta hai (official Zoom RTMS / Meet API paid plan maangte hain).

---

## 7. Tests
```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```
Extraction, dates, transcript parsing, transcription, aur saare API endpoints cover hain.

## 8. Optional: AI extraction
```powershell
$env:OPENAI_API_KEY="sk-..."       # PowerShell   (cmd: set OPENAI_API_KEY=sk-...)
```
Backend restart → "Use AI extraction" enable. Fail ho to demo mode par wapas aur wajah `notice` mein.
Optional: `OPENAI_MODEL`, `OPENAI_BASE_URL`, `WHISPER_MODEL` (tiny | base | small).

## 9. Masle aur hal
| Masla | Hal |
|---|---|
| Red "Backend NOT reachable" | `run_backend.bat` chalao; terminal band mat karo |
| `No module named 'core'` | `core/` folder `backend/` ke **andar** ho, `__init__.py` ke sath |
| `uvicorn not recognized` | `python -m uvicorn main:app --reload --port 8000` |
| Audio tab: "install python-multipart" | `pip install -r requirements.txt` dobara + backend restart |
| Audio tab: "install faster-whisper" | `install_audio.bat` (ya `OPENAI_API_KEY`) |
| Live mic nahi chalta | Chrome/Edge, mic allow, `127.0.0.1`/`localhost` par kholo (file:// nahi) |
| Purani styling | `Ctrl + F5` |
| "Koi action item nahi mila" | Demo mode ko "Name will … by Friday." jaisi English sentences chahiye |
