/* ============================================================================
   script.js — FRONTEND KA ASLI LOGIC

   Yeh file backend (FastAPI, http://127.0.0.1:8000) ko fetch() se call karti
   hai aur page update karti hai. Python/extraction ka koi code yahan nahi.

   Sections:
     1. Config + helpers (apiCall, toast, escapeHtml)
     2. Input tabs: paste / LIVE MIC / AUDIO record+upload / transcript FILE
     3. Extract
     4. Render: tasks, JSON, dispatch, audit
     5. Startup
   ============================================================================ */

// Backend ka address. Port badle to sirf yeh ek line badalni hai.
const BACKEND_URL = "https://backend-rust-three-25.vercel.app";

const SAMPLE_TRANSCRIPT =
  "Ahmed will fix the login bug by Friday.\n" +
  "Sara will prepare the presentation by Monday.\n" +
  "Ali will review the project report by Wednesday.";

const $ = (id) => document.getElementById(id);

const elTranscript = $("transcript-input");
const elExtractBtn = $("btn-extract");
const elUseAiCheckbox = $("use-ai-checkbox");
const elModeLabel = $("extract-mode-label");
const elExtractError = $("extract-error");
const elExtractNotice = $("extract-notice");
const elTasksContainer = $("tasks-container");
const elTaskSummary = $("task-summary");
const elJsonOutput = $("json-output");
const elDispatchContainer = $("dispatch-container");
const elAuditContainer = $("audit-container");
const elBackendStatus = $("backend-status");
const elMeetingDate = $("meeting-date");

// Dispatch ke jawab (fake Trello/Notion/Slack responses) yahan yaad rakhte hain
// taake page dobara render hone par ghayab na ho jayein.
let dispatchResults = {};

// ============================================================================
// 1. HELPERS
// ============================================================================

// HTML-safe banata hai (quotes bhi — attribute injection se bachne ke liye).
function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// Chhota popup message (alert() ke bajaye)
function toast(message, type = "info") {
  const host = $("toast-host");
  if (!host) return;
  const el = document.createElement("div");
  el.className = `toast toast-${type}`;
  el.textContent = message;
  host.appendChild(el);
  setTimeout(() => el.classList.add("hide"), 3800);
  setTimeout(() => el.remove(), 4300);
}

function errorMessageFrom(data) {
  const d = data && data.detail;
  if (!d) return "Request failed.";
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => e.msg || JSON.stringify(e)).join("; ");   // FastAPI 422
  if (d.message) return d.message;
  return JSON.stringify(d);
}

// JSON request
async function apiCall(path, options = {}) {
  const response = await fetch(BACKEND_URL + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorMessageFrom(data));
  return data;
}

// File upload (FormData) — Content-Type browser khud lagata hai
async function apiUpload(path, formData) {
  const response = await fetch(BACKEND_URL + path, { method: "POST", body: formData });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorMessageFrom(data));
  return data;
}

// Transcript box mein nayi line jod deta hai
function appendTranscript(text) {
  const clean = (text || "").trim();
  if (!clean) return;
  elTranscript.value = elTranscript.value.trim()
    ? elTranscript.value.replace(/\s+$/, "") + "\n" + clean
    : clean;
  elTranscript.scrollTop = elTranscript.scrollHeight;
}

// VTT / SRT file ko saaf text mein badalta hai (timestamps, cue numbers hata deta hai).
// "Ahmed: I will ..." wali speaker labels rehti hain.
function cleanSubtitleText(raw) {
  const out = [];
  for (const rawLine of String(raw).replace(/\r/g, "").split("\n")) {
    let line = rawLine.trim();
    if (!line) continue;
    if (/^WEBVTT/i.test(line) || /^NOTE\s/.test(line)) continue;
    if (/-->/.test(line)) continue;
    if (/^\d+$/.test(line)) continue;
    const voice = line.match(/^<v(?:\.\w+)*\s+([^>]+)>(.*)$/);
    if (voice) line = `${voice[1].trim()}: ${voice[2]}`;
    line = line.replace(/<\/?[a-zA-Z][^>]*>/g, "").trim();
    if (line) out.push(line);
  }
  return out.join("\n");
}

// ============================================================================
// 2. INPUT TABS
// ============================================================================

document.querySelectorAll(".tab").forEach((tabBtn) => {
  tabBtn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === tabBtn));
    document.querySelectorAll(".tab-panel").forEach((p) =>
      p.classList.toggle("active", p.id === `panel-${tabBtn.dataset.tab}`)
    );
  });
});

$("btn-load-sample").addEventListener("click", () => {
  elTranscript.value = SAMPLE_TRANSCRIPT;
});

$("btn-clear").addEventListener("click", () => {
  elTranscript.value = "";
  elTranscript.focus();
});

// ---------------------------------------------------------------- LIVE MIC --
// Browser ka built-in Web Speech API (Chrome / Edge). Free; audio browser ke
// speech service (Google) tak jati hai. Backend ki zaroorat nahi.
const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let liveWanted = false;

function setLiveUi(listening, message = "") {
  $("btn-live-start").disabled = listening;
  $("btn-live-stop").disabled = !listening;
  $("live-lang").disabled = listening;
  const status = $("live-status");
  status.textContent = listening ? "● Listening… bolo" : message;
  status.classList.toggle("recording", listening);
  if (!listening) $("live-interim").textContent = "";
}

function punctuate(text) {
  let t = text.trim();
  if (!t) return "";
  t = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(t) ? t : t + ".";
}

function startLive() {
  if (!SpeechRecognitionCtor) {
    toast("Live mic ke liye Google Chrome ya Microsoft Edge use karo.", "error");
    setLiveUi(false, "Yeh browser speech recognition support nahi karta.");
    return;
  }
  recognition = new SpeechRecognitionCtor();
  recognition.lang = $("live-lang").value;
  recognition.continuous = true;
  recognition.interimResults = true;

  recognition.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const text = result[0].transcript;
      if (result.isFinal) appendTranscript(punctuate(text));
      else interim += text + " ";
    }
    $("live-interim").textContent = interim;
  };

  recognition.onerror = (event) => {
    if (event.error === "no-speech" || event.error === "aborted") return;
    liveWanted = false;
    const messages = {
      "not-allowed": "Mic ki permission block hai. Address bar mein mic icon se allow karo.",
      "service-not-allowed": "Mic ki permission block hai. Address bar mein mic icon se allow karo.",
      "audio-capture": "Koi microphone nahi mila.",
      network: "Speech service tak internet nahi pahunch raha.",
    };
    const msg = messages[event.error] || `Speech error: ${event.error}`;
    toast(msg, "error");
    setLiveUi(false, msg);
  };

  // Chrome kuch der khamoshi ke baad khud ruk jata hai — dobara start kar dete hain.
  recognition.onend = () => {
    if (liveWanted) {
      try { recognition.start(); } catch (_) { /* already started */ }
    } else {
      setLiveUi(false, "Stopped.");
    }
  };

  liveWanted = true;
  try {
    recognition.start();
    setLiveUi(true);
  } catch (err) {
    liveWanted = false;
    setLiveUi(false, "Start nahi ho saka: " + err.message);
  }
}

function stopLive() {
  liveWanted = false;
  if (recognition) recognition.stop();
  setLiveUi(false, "Stopped. Ab 'Extract Action Items' dabao.");
}

$("btn-live-start").addEventListener("click", startLive);
$("btn-live-stop").addEventListener("click", stopLive);
if (!SpeechRecognitionCtor) {
  $("live-status").textContent = "⚠ Is browser mein live mic support nahi — Chrome/Edge use karo.";
}

// ----------------------------------------------------- AUDIO RECORD / UPLOAD --
let mediaRecorder = null;
let recChunks = [];
let recStream = null;
let recTimerId = null;
let recStartedAt = 0;
let capabilities = null;

function setAudioStatus(message, busy = false) {
  const el = $("audio-status");
  el.textContent = message;
  el.classList.toggle("recording", busy);
}

async function transcribeAudio(blobOrFile, filename) {
  if (capabilities && !capabilities.transcription.available) {
    toast("Backend par transcription engine installed nahi hai (neeche hint dekho).", "error");
    return;
  }
  const form = new FormData();
  form.append("file", blobOrFile, filename);
  form.append("language", $("audio-lang").value);

  setAudioStatus("⏳ Transcribing… (pehli dafa model download hone mein 1-2 minute lag sakte hain)", true);
  $("btn-rec-start").disabled = true;
  try {
    const data = await apiUpload("/api/transcribe", form);
    appendTranscript(data.text);
    setAudioStatus(`✅ Done (${data.engine}). Text transcript box mein add ho gaya.`);
    toast("Audio transcribe ho gayi.", "success");
  } catch (err) {
    setAudioStatus("❌ " + err.message);
    toast(err.message, "error");
  } finally {
    $("btn-rec-start").disabled = false;
  }
}

function pickRecorderMime() {
  if (!window.MediaRecorder) return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  return candidates.find((m) => MediaRecorder.isTypeSupported(m)) || "";
}

function extensionForMime(mime) {
  if (mime.includes("mp4")) return "m4a";
  if (mime.includes("ogg")) return "ogg";
  return "webm";
}

async function startRecording() {
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    toast("Is browser mein audio recording support nahi.", "error");
    return;
  }
  try {
    recStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    toast("Mic ki permission nahi mili.", "error");
    setAudioStatus("❌ Mic permission denied.");
    return;
  }
  const mime = pickRecorderMime();
  recChunks = [];
  mediaRecorder = new MediaRecorder(recStream, mime ? { mimeType: mime } : undefined);
  mediaRecorder.ondataavailable = (e) => { if (e.data && e.data.size) recChunks.push(e.data); };
  mediaRecorder.onstop = async () => {
    recStream.getTracks().forEach((t) => t.stop());
    clearInterval(recTimerId);
    $("rec-timer").textContent = "";
    $("rec-timer").classList.remove("recording");
    const type = mediaRecorder.mimeType || mime || "audio/webm";
    const blob = new Blob(recChunks, { type });
    const preview = $("rec-preview");
    preview.src = URL.createObjectURL(blob);
    preview.hidden = false;
    await transcribeAudio(blob, `recording.${extensionForMime(type)}`);
  };
  mediaRecorder.start();

  $("btn-rec-start").disabled = true;
  $("btn-rec-stop").disabled = false;
  $("rec-timer").classList.add("recording");
  setAudioStatus("");
  recStartedAt = Date.now();
  recTimerId = setInterval(() => {
    const s = Math.floor((Date.now() - recStartedAt) / 1000);
    $("rec-timer").textContent = `● Recording ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }, 250);
}

function stopRecording() {
  $("btn-rec-stop").disabled = true;
  $("btn-rec-start").disabled = false;
  if (mediaRecorder && mediaRecorder.state !== "inactive") mediaRecorder.stop();
}

$("btn-rec-start").addEventListener("click", startRecording);
$("btn-rec-stop").addEventListener("click", stopRecording);

$("audio-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  if (file.size > 25 * 1024 * 1024) {
    toast("File 25 MB se badi hai.", "error");
    return;
  }
  const preview = $("rec-preview");
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
  await transcribeAudio(file, file.name);
});

// ------------------------------------------------------ TRANSCRIPT FILE ------
$("text-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  if (file.size > 2 * 1024 * 1024) {
    toast("Transcript file 2 MB se badi hai.", "error");
    return;
  }
  const raw = await file.text();
  const cleaned = /\.(vtt|srt)$/i.test(file.name) || /-->/.test(raw) ? cleanSubtitleText(raw) : raw.trim();
  if (!cleaned) {
    toast("File khaali hai.", "error");
    return;
  }
  elTranscript.value = cleaned;
  toast(`"${file.name}" load ho gayi. Ab Extract dabao.`, "success");
});

// ============================================================================
// 3. EXTRACT
// ============================================================================

async function runExtract() {
  elExtractError.textContent = "";
  elExtractNotice.textContent = "";
  const transcript = elTranscript.value.trim();
  if (!transcript) {
    elExtractError.textContent = "Pehle transcript paste/record karo (ya sample load karo).";
    return;
  }

  elExtractBtn.disabled = true;
  elExtractBtn.textContent = "Extracting…";
  try {
    const data = await apiCall("/api/extract", {
      method: "POST",
      body: JSON.stringify({
        transcript,
        use_ai: elUseAiCheckbox.checked && !elUseAiCheckbox.disabled,
        meeting_date: elMeetingDate.value || null,
      }),
    });

    elModeLabel.textContent =
      "Last run used: " + (data.mode === "ai" ? "🤖 AI extraction" : "🧩 Demo (rule-based) extraction") +
      ` · meeting date ${data.meeting_date}`;
    if (data.notice) elExtractNotice.textContent = "⚠️ " + data.notice;
    dispatchResults = {};
    await refreshEverything();

    if (!data.tasks.length) {
      elExtractError.textContent =
        "Koi action item nahi mila. Demo mode English sentences dhoondta hai jaise " +
        "'Ahmed will fix the bug by Friday.' ya 'Sara, can you send the report tomorrow?'";
    } else {
      toast(`${data.tasks.length} action item(s) mile.`, "success");
    }
  } catch (err) {
    elExtractError.textContent = "Error: " + err.message;
  } finally {
    elExtractBtn.disabled = false;
    elExtractBtn.textContent = "🔍 Extract Action Items";
  }
}

elExtractBtn.addEventListener("click", runExtract);
elTranscript.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") runExtract();
});

// ============================================================================
// 4. RENDER
// ============================================================================

function renderSummary(tasks) {
  if (!tasks.length) { elTaskSummary.textContent = ""; return; }
  const count = (s) => tasks.filter((t) => t.status === s).length;
  elTaskSummary.textContent =
    `${tasks.length} tasks · ${count("approved")} approved · ${count("pending")} pending · ${count("rejected")} rejected`;
}

function renderTasks(tasks, validationMap) {
  renderSummary(tasks);
  if (!tasks.length) {
    elTasksContainer.innerHTML = '<p class="empty-hint">No tasks yet. Extract action items from a transcript above.</p>';
    return;
  }

  elTasksContainer.innerHTML = "";
  tasks.forEach((task) => {
    const problems = validationMap[task.id] || [];

    const card = document.createElement("div");
    card.className = `task-card status-${task.status}`;
    card.innerHTML = `
      <div class="row between">
        <strong>${escapeHtml(task.task) || "(empty task)"}</strong>
        <span class="status-tag ${escapeHtml(task.status)}">${escapeHtml(task.status)}</span>
      </div>

      <div class="field-grid">
        <div>
          <label>Task</label>
          <input type="text" data-field="task" value="${escapeHtml(task.task)}" />
        </div>
        <div>
          <label>Assignee</label>
          <input type="text" data-field="assignee" value="${escapeHtml(task.assignee)}" />
        </div>
        <div>
          <label>Due date (YYYY-MM-DD)</label>
          <input type="text" data-field="due_date" value="${escapeHtml(task.due_date)}" placeholder="2026-12-18 ya 'Friday'" />
        </div>
        <div>
          <label>Priority</label>
          <select data-field="priority">
            ${["High", "Medium", "Low"]
              .map((p) => `<option value="${p}" ${p === task.priority ? "selected" : ""}>${p}</option>`)
              .join("")}
          </select>
        </div>
      </div>
      <div>
        <label>Evidence (source sentence)</label>
        <input type="text" data-field="evidence" value="${escapeHtml(task.evidence)}" />
      </div>

      <p class="${problems.length ? "validation-bad" : "validation-ok"}">
        ${problems.length
          ? "⚠ " + escapeHtml(problems.join(" "))
          : "✓ Validation passed — all required fields present."}
      </p>

      <div class="row">
        <button class="btn-approve btn-small" data-action="approve" type="button">✅ Approve</button>
        <button class="btn-reject btn-small" data-action="reject" type="button">❌ Reject</button>
        <button class="btn-save btn-small" data-action="save" type="button">💾 Save edits</button>
      </div>
    `;

    const approveBtn = card.querySelector('[data-action="approve"]');
    const rejectBtn = card.querySelector('[data-action="reject"]');
    if (problems.length || task.status === "approved") approveBtn.disabled = true;
    if (task.status === "rejected") rejectBtn.disabled = true;

    const readFields = () => {
      const updates = {};
      card.querySelectorAll("[data-field]").forEach((input) => { updates[input.dataset.field] = input.value; });
      return updates;
    };

    card.querySelector('[data-action="save"]').addEventListener("click", async () => {
      try {
        await apiCall(`/api/tasks/${task.id}`, { method: "PUT", body: JSON.stringify(readFields()) });
        await refreshEverything();
        toast("Edits save ho gaye.", "success");
      } catch (err) {
        toast("Save nahi hua: " + err.message, "error");
      }
    });

    approveBtn.addEventListener("click", async () => {
      try {
        // Pehle jo edits box mein hain unhe save karo, phir approve
        await apiCall(`/api/tasks/${task.id}`, { method: "PUT", body: JSON.stringify(readFields()) });
        await apiCall(`/api/tasks/${task.id}/approve`, { method: "POST" });
        await refreshEverything();
        toast("Task approved.", "success");
      } catch (err) {
        await refreshEverything();
        toast(err.message, "error");
      }
    });

    rejectBtn.addEventListener("click", async () => {
      try {
        await apiCall(`/api/tasks/${task.id}/reject`, { method: "POST" });
        await refreshEverything();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    elTasksContainer.appendChild(card);
  });
}

// Slide 6 ki JSON schema (5 fields, priority lowercase) + status
function jsonViewOf(tasks) {
  return tasks.map((t) => ({
    task: t.task,
    assignee: t.assignee,
    due_date: t.due_date,
    priority: (t.priority || "").toLowerCase(),
    evidence: t.evidence,
    status: t.status,
  }));
}

let lastJsonText = "";

function renderJson(tasks) {
  if (!tasks.length) {
    lastJsonText = "";
    elJsonOutput.textContent = "JSON output will appear here after extraction.";
    return;
  }
  lastJsonText = JSON.stringify(jsonViewOf(tasks), null, 2);
  elJsonOutput.textContent = lastJsonText;
}

$("btn-copy-json").addEventListener("click", async () => {
  if (!lastJsonText) return toast("Abhi koi JSON nahi hai.", "error");
  try {
    await navigator.clipboard.writeText(lastJsonText);
    toast("JSON copy ho gaya.", "success");
  } catch (_) {
    toast("Copy nahi ho saka — box se manually select karo.", "error");
  }
});

$("btn-download-json").addEventListener("click", async () => {
  try {
    // Final "strict JSON schema" export (sirf APPROVED tasks) — backend se
    const approved = await apiCall("/api/export");
    if (!approved.length) return toast("Pehle kam az kam ek task approve karo.", "error");
    const blob = new Blob([JSON.stringify(approved, null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `action-items-approved-${todayIso()}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(link.href);
    toast(`${approved.length} approved task(s) export ho gaye.`, "success");
  } catch (err) {
    toast("Export nahi hua: " + err.message, "error");
  }
});

function renderDispatch(tasks) {
  const approved = tasks.filter((t) => t.status === "approved");
  if (!approved.length) {
    elDispatchContainer.innerHTML = '<p class="empty-hint">Approve at least one task above to enable dispatch.</p>';
    return;
  }

  elDispatchContainer.innerHTML = "";
  approved.forEach((task) => {
    const row = document.createElement("div");
    row.className = "dispatch-row";
    const sent = task.dispatched_to || [];
    row.innerHTML = `
      <strong>${escapeHtml(task.task)}</strong> — ${escapeHtml(task.assignee)}, due ${escapeHtml(task.due_date)}
      <div class="row">
        ${["Trello", "Notion", "Slack"].map((tool) => sent.includes(tool)
          ? `<button class="btn-secondary btn-small" disabled type="button">✓ Sent to ${tool}</button>`
          : `<button class="btn-secondary btn-small" data-tool="${tool}" type="button">Send to ${tool}</button>`
        ).join("")}
      </div>
      <div class="dispatch-result-area"></div>
    `;

    const area = row.querySelector(".dispatch-result-area");
    (dispatchResults[task.id] || []).forEach((res) => area.appendChild(buildResultBox(res)));

    row.querySelectorAll("[data-tool]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tool = btn.dataset.tool;
        btn.disabled = true;
        try {
          const result = await apiCall(`/api/tasks/${task.id}/dispatch/${tool}`, { method: "POST" });
          (dispatchResults[task.id] = dispatchResults[task.id] || []).push(result);
          await refreshEverything();
        } catch (err) {
          btn.disabled = false;
          toast("Dispatch failed: " + err.message, "error");
        }
      });
    });

    elDispatchContainer.appendChild(row);
  });
}

function buildResultBox(result) {
  const box = document.createElement("div");
  box.className = "dispatch-result";
  box.innerHTML = `✅ ${escapeHtml(result.message)}<pre>${escapeHtml(JSON.stringify(result.details, null, 2))}</pre>`;
  return box;
}

async function refreshAudit() {
  const data = await apiCall("/api/audit");
  if (!data.log.length) {
    elAuditContainer.innerHTML = '<p class="empty-hint">No activity yet.</p>';
    return;
  }
  elAuditContainer.innerHTML = data.log
    .map((e) => `<div class="audit-line">[${escapeHtml(e.time)}] <b>${escapeHtml(e.event)}</b> — “${escapeHtml(e.task)}”</div>`)
    .join("");
}

// Backend se poori current state mangwa kar sab sections dobara banata hai.
async function refreshEverything() {
  const data = await apiCall("/api/tasks");
  renderTasks(data.tasks, data.validation);
  renderJson(data.tasks);
  renderDispatch(data.tasks);
  await refreshAudit();
}

$("btn-reset").addEventListener("click", async () => {
  try {
    await apiCall("/api/reset", { method: "POST" });
    dispatchResults = {};
    elTranscript.value = "";
    elModeLabel.textContent = "";
    elExtractError.textContent = "";
    await refreshEverything();
  } catch (err) {
    toast(err.message, "error");
  }
});

// ============================================================================
// 5. STARTUP
// ============================================================================

async function loadCapabilities() {
  const box = $("audio-capability");
  try {
    capabilities = await apiCall("/api/capabilities");
  } catch (_) {
    box.className = "notice warn";
    box.textContent = "Backend se connect nahi ho saka — pehle backend chalao.";
    return;
  }

  const t = capabilities.transcription;
  if (!capabilities.audio_upload_supported) {
    box.className = "notice warn";
    box.textContent = "Audio upload ke liye backend mein `pip install python-multipart` chalao, phir backend restart karo.";
  } else if (t.available) {
    box.className = "notice ok";
    box.textContent = `✅ Transcription ready: ${t.engine} (model: ${t.model}).`;
  } else {
    box.className = "notice warn";
    box.textContent = "⚠ " + t.hint;
  }

  if (!capabilities.ai_extraction) {
    elUseAiCheckbox.checked = false;
    elUseAiCheckbox.disabled = true;
    $("ai-label-text").textContent = "AI extraction (backend par OPENAI_API_KEY set nahi — demo mode chalega)";
  }
}

async function checkBackend() {
  try {
    await apiCall("/");
    elBackendStatus.textContent = "Backend connected ✓";
    elBackendStatus.className = "status-pill status-ok";
    return true;
  } catch (_) {
    elBackendStatus.textContent = "Backend NOT reachable — start it first (see README)";
    elBackendStatus.className = "status-pill status-error";
    return false;
  }
}

(async function init() {
  elMeetingDate.value = todayIso();
  $("export-link").href = BACKEND_URL + "/api/export";
  if (await checkBackend()) {
    await loadCapabilities();
    try { await refreshEverything(); } catch (_) { /* pehli dafa khaali hoga */ }
  } else {
    $("audio-capability").className = "notice warn";
    $("audio-capability").textContent = "Backend band hai — pehle backend chalao.";
  }
})();
