"""
========================================================================
extraction.py — Transcript se tasks nikalne ka ASLI LOGIC (AI ka dimagh)
========================================================================
Slides (slide 5) ke pipeline stages yahan implement hain:

  1. SEGMENTATION      parse_transcript()      speaker turns, timestamps, VTT/SRT
  2. CANDIDATE DETECT  _COMMIT_RE / _ADDRESSEE_RE / _REQUEST_RE
  3. EXTRACTION        extract_tasks_demo() (rules)  ya  extract_tasks_ai() (LLM)
  4. NORMALIZATION     normalize_deadline()    "Friday" -> "2026-12-04" (ISO)
  5. HUMAN GUARDRAIL   backend/main.py mein approve / reject

DO MODES:
  * DEMO MODE -> Regex se. Bina API key / internet ke chalta hai. Hamesha available.
  * AI MODE   -> OPENAI_API_KEY set ho to asli LLM. Fail ho to demo mode par
                 wapas, aur wajah user ko `notice` mein dikhai jati hai.

Jahan assignee pata na ho ("We will ...", "They should ...", speaker unknown)
wahan assignee KHAALI chhora jata hai, taake validation fail ho aur insaan
(human review) naam bhar de — galat naam guess karne se behtar hai.
========================================================================
"""

from __future__ import annotations

import calendar
import json
import logging
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


# ==========================================================================
# DATA MODEL
# ==========================================================================

@dataclass
class Task:
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    task: str = ""
    assignee: str = ""
    due_date: str = ""                 # ISO "YYYY-MM-DD" (ya khaali / as-is agar samajh na aaye)
    priority: str = "Medium"           # UI mein Title-case; JSON output mein lowercase
    evidence: str = ""
    status: str = "pending"            # pending -> approved / rejected
    dispatched_to: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Poora object (API responses ke liye)."""
        return asdict(self)

    def to_json_dict(self) -> dict:
        """
        Slide 6 ki JSON schema: sirf 5 fields, priority LOWERCASE
        ("high"/"medium"/"low"). UI ke liye Task.priority Title-case rehta hai.
        """
        return {
            "task": self.task,
            "assignee": self.assignee,
            "due_date": self.due_date,
            "priority": (self.priority or "").lower(),
            "evidence": self.evidence,
        }


@dataclass
class Turn:
    """Transcript ki ek 'speaker turn' (kaun bola, kya bola, kab)."""
    speaker: str
    text: str
    timestamp: str = ""


# ==========================================================================
# STAGE 4: DATE NORMALIZATION  ("Friday" -> "2026-12-04")
# ==========================================================================

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
_DAY_NAMES = "|".join(_WEEKDAYS)

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sept": 9, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))

_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_NUMBER_WORD_NAMES = "|".join(_NUMBER_WORDS)

_ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_PREPOSITION = r"(?:by|before|until|till|on|due|for|no\s+later\s+than)"
_DAYPART = r"(?:morning|afternoon|evening|night|eod|cob)"

# Sentence ke andar deadline dhoondne ke phrases.
_DEADLINE_CORE = (
    rf"(?:(?:next|this|coming)\s+)?(?:{_DAY_NAMES})(?!'s)(?:\s+{_DAYPART})?"
    rf"|today|tonight|tomorrow(?:\s+{_DAYPART})?"
    r"|end\s+of\s+(?:the\s+)?(?:day|week|month)|eod|eow|eom|cob"
    r"|(?:next|this)\s+week|next\s+month"
    r"|\d{4}-\d{2}-\d{2}"
    rf"|(?:{_MONTH_NAMES})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTH_NAMES})\.?(?:,?\s+\d{{4}})?"
    rf"|in\s+(?:\d+|{_NUMBER_WORD_NAMES})\s+(?:day|week)s?"
)
_DEADLINE_RE = re.compile(
    rf"\b(?:{_PREPOSITION}\s+(?:the\s+)?)?(?:{_DEADLINE_CORE})\b",
    re.IGNORECASE,
)
_STRONG_DEADLINE_RE = re.compile(r"(?:by|before|until|till|due|no\s+later\s+than)\b", re.IGNORECASE)
# "by end of sprint" jaisa phrase jo date nahi ban sakta: as-is rakho (validation flag karegi).
_UNPARSED_BY_RE = re.compile(r"\b(?:by|before|until|no\s+later\s+than)\s+(?P<d>[^,;.!?]+)", re.IGNORECASE)

_MONTH_DAY_RE = re.compile(
    rf"(?P<m>{_MONTH_NAMES})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y>\d{{4}}))?"
)
_DAY_MONTH_RE = re.compile(
    rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_MONTH_NAMES})\.?(?:,?\s+(?P<y>\d{{4}}))?"
)


def is_iso_date(value: str) -> bool:
    """True agar value asli calendar date hai YYYY-MM-DD format mein."""
    if not _ISO_RE.fullmatch((value or "").strip()):
        return False
    try:
        date.fromisoformat(value.strip())
        return True
    except ValueError:
        return False


def _last_day_of_month(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _month_day(month: int, day: int, reference_date: date) -> Optional[date]:
    """'December 15' -> is saal ki date; agar guzar chuki ho to agle saal ki."""
    for year in (reference_date.year, reference_date.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        if candidate >= reference_date:
            return candidate
    return None


def normalize_deadline(raw_deadline: str, reference_date: Optional[date] = None) -> str:
    """
    "NORMALIZATION" STAGE (slide 5 stage 4 + slide 6 schema):
    Natural-language deadline ko ISO 8601 (YYYY-MM-DD) mein badalta hai.

    Examples (reference = Thursday 2026-12-03):
        "Friday"        -> "2026-12-04"      "next Monday"  -> "2026-12-14"
        "tomorrow"      -> "2026-12-04"      "EOD"          -> "2026-12-03"
        "end of week"   -> "2026-12-04"      "next week"    -> "2026-12-07" (Monday)
        "end of month"  -> "2026-12-31"      "in 3 days"    -> "2026-12-06"
        "Dec 15th", "15 December", "2026-10-05"
        "end of sprint" -> "end of sprint"   (samajh nahi aaya -> as-is; validation
                                              isko flag karti hai, insaan sahi date daalta hai)
    reference_date = meeting ki date (default: aaj).
    """
    ref = reference_date or date.today()
    original = (raw_deadline or "").strip()
    if not original:
        return ""

    text = re.sub(r"\s+", " ", original.lower()).strip(" .,;:!?")
    text = re.sub(rf"^{_PREPOSITION}\s+", "", text)      # "by Friday" -> "friday"
    text = re.sub(r"^(?:the|this)\s+", "", text)          # "the end of the week", "this friday"
    text = re.sub(rf" {_DAYPART}$", "", text)             # "friday morning" -> "friday"

    if _ISO_RE.fullmatch(text):
        return text if is_iso_date(text) else original

    if text in ("today", "tonight", "eod", "cob", "end of day", "end of the day"):
        return ref.isoformat()
    if text == "tomorrow":
        return (ref + timedelta(days=1)).isoformat()

    m = re.fullmatch(rf"in (\d{{1,3}}|{_NUMBER_WORD_NAMES}) (day|week)s?", text)
    if m:
        amount = int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS[m.group(1)]
        return (ref + timedelta(days=amount * (7 if m.group(2) == "week" else 1))).isoformat()

    if re.fullmatch(r"end of (?:the )?week|eow|week", text):      # is hafte ka Friday
        return (ref + timedelta(days=(4 - ref.weekday()) % 7)).isoformat()
    if text == "next week":                                       # agle hafte ka Monday
        return (ref + timedelta(days=7 - ref.weekday())).isoformat()
    if re.fullmatch(r"end of (?:the )?month|eom|month", text):
        return _last_day_of_month(ref.year, ref.month).isoformat()
    if text == "next month":
        year, month = (ref.year + 1, 1) if ref.month == 12 else (ref.year, ref.month + 1)
        return _last_day_of_month(year, month).isoformat()

    for pattern in (_MONTH_DAY_RE, _DAY_MONTH_RE):
        m = pattern.fullmatch(text)
        if m:
            month, day = _MONTHS[m.group("m")], int(m.group("d"))
            try:
                resolved = date(int(m.group("y")), month, day) if m.group("y") else _month_day(month, day, ref)
            except ValueError:
                resolved = None
            return resolved.isoformat() if resolved else original

    m = re.fullmatch(rf"(?:(next|coming) )?({_DAY_NAMES})", text)
    if m:
        days_ahead = (_WEEKDAYS[m.group(2)] - ref.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7      # meeting wale din hi deadline ka matlab nahi -> agla hafta
        if m.group(1) == "next":
            days_ahead += 7
        return (ref + timedelta(days=days_ahead)).isoformat()

    return original


# ==========================================================================
# STAGE 1: SEGMENTATION  (transcript -> speaker turns)
# ==========================================================================
# Supported input:
#   * plain text (har line / sentence)           * "Ahmed: I will fix it by Friday."
#   * "[00:01:23] Ahmed: ..." / "00:01:23 Ahmed: ..."
#   * WebVTT / SRT files (Zoom, Google Meet, Teams exports), <v Name> voice tags

_TS_PREFIX_RE = re.compile(r"^\s*[\[\(]?(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)[\]\)]?\s*[-–]?\s*")
_CUE_TIMING_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3}\s*-->\s*\d")
_VOICE_TAG_RE = re.compile(r"^<v(?:\.\w+)*\s+([^>]+)>(.*)$")
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_SPEAKER_LINE_RE = re.compile(
    r"^(?P<speaker>[A-Z][A-Za-z.'\-]*(?:\s[A-Z][A-Za-z.'\-]*){0,2})\s*:\s+(?P<text>\S.*)$"
)
_NOT_SPEAKERS = {   # "Action item: ..." jaisi labels speaker nahi hoti
    "action", "action item", "action items", "note", "notes", "decision", "decisions",
    "agenda", "todo", "to-do", "summary", "topic", "next steps", "reminder", "update",
}


def _normalize_text(text: str) -> str:
    return (
        text.replace("\u2019", "'").replace("\u2018", "'")
        .replace("\u201c", '"').replace("\u201d", '"')
        .replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    )


def parse_transcript(transcript: str) -> List[Turn]:
    """Raw transcript ko Turn objects ki list mein todta hai."""
    turns: List[Turn] = []
    for raw_line in _normalize_text(transcript).split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if line.upper().startswith("WEBVTT") or line.startswith("NOTE "):
            continue
        if _CUE_TIMING_RE.search(line) or line.isdigit():
            continue                       # VTT/SRT cue timing ya cue number

        speaker, timestamp = "", ""
        voice = _VOICE_TAG_RE.match(line)
        if voice:                          # <v Ahmed>text</v>
            speaker, line = voice.group(1).strip(), voice.group(2)
        line = _HTML_TAG_RE.sub("", line).strip()

        ts = _TS_PREFIX_RE.match(line)
        if ts:
            timestamp = ts.group(1)
            line = line[ts.end():].strip()

        if not speaker:
            sp = _SPEAKER_LINE_RE.match(line)
            if sp and sp.group("speaker").lower() not in _NOT_SPEAKERS:
                speaker, line = sp.group("speaker").strip(), sp.group("text").strip()

        if line:
            turns.append(Turn(speaker=speaker, text=line, timestamp=timestamp))
    return turns


def _split_sentences(text: str) -> List[str]:
    text = re.sub(r"\s+", " ", text.strip())
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


# ==========================================================================
# STAGE 2: CANDIDATE DETECTION  (kaun sa sentence 'commitment' hai)
# ==========================================================================

# Din / mahine ke naam ("Friday", "October") kabhi naam ka hissa nahi hote.
_NOT_A_NAME_START = rf"(?!(?i:{_DAY_NAMES}|{_MONTH_NAMES}|today|tomorrow|tonight)\b)"
_NAME = rf"{_NOT_A_NAME_START}[A-Z][a-z]+(?:\s{_NOT_A_NAME_START}[A-Z][a-z]+)?"
_PRONOUN = r"(?:[Ww]e|[Tt]hey|[Hh]e|[Ss]he)(?![A-Za-z])"
_WHO = rf"(?:I(?![A-Za-z])|{_PRONOUN}|{_NAME}(?:\s+(?:and|&)\s+{_NAME})*)"
_MODAL = (
    r"(?i:'ll|\s+(?:will|shall|needs?\s+to|must|should|has\s+to|have\s+to|"
    r"is\s+going\s+to|are\s+going\s+to|am\s+going\s+to|is\s+supposed\s+to|can|"
    r"agreed\s+to|volunteered\s+to|promised\s+to))"
)

# "Ahmed will fix the bug by Friday."  /  "I'll send the report tomorrow."
_COMMIT_RE = re.compile(rf"(?<![A-Za-z])(?P<who>{_WHO}){_MODAL}\s+(?P<rest>.+)$")
# Sirf run-on sentences todne ke liye (sirf start position chahiye)
_COMMIT_START_RE = re.compile(rf"(?<![A-Za-z]){_WHO}{_MODAL}\s+\S")
# "Sara, you should update the docs by Monday."
_ADDRESSEE_RE = re.compile(rf"(?<![A-Za-z])(?P<who>{_NAME})\s*,\s*(?i:you){_MODAL}\s+(?P<rest>.+)$")
# "Sara, can you prepare the slides by Monday?"
_REQUEST_RE = re.compile(
    rf"(?<![A-Za-z])(?P<who>{_NAME})\s*,\s*(?i:can|could|would|will)\s+you\s+(?:(?i:please)\s+)?(?P<rest>.+)$"
)

_FILLER_WORDS = {
    "so", "okay", "ok", "then", "also", "and", "but", "well", "right", "alright", "yes",
    "yeah", "great", "sure", "thanks", "thank", "now", "next", "hi", "hello", "good",
    "please", "first", "second", "finally", "maybe", "perhaps", "actually", "basically", "hey",
}
_NOT_NAMES = {   # inhe naam samajh kar task nahi banta (sentence skip)
    "it", "this", "that", "there", "these", "those", "what", "who", "when", "where",
    "which", "how", "if", "the", "a", "an", "my", "our", "their", "his", "her", "its",
    "everything", "nothing", "something", "anything", "nobody", "yesterday",
    "today", "tomorrow", "tonight", *_WEEKDAYS.keys(), *_MONTHS.keys(),
}

# Deadline na ho (ya sirf "on/for" ho) to task tab hi maana jaye jab pehla lafz kaam wala verb ho.
_ACTION_VERBS = {
    "fix", "prepare", "review", "send", "update", "create", "write", "check", "test",
    "deploy", "schedule", "finish", "complete", "submit", "share", "contact", "call",
    "email", "design", "build", "implement", "draft", "organize", "organise", "arrange",
    "follow", "investigate", "look", "set", "make", "finalize", "finalise", "upload",
    "publish", "plan", "research", "handle", "take", "own", "book", "order", "confirm",
    "clean", "merge", "release", "document", "analyze", "analyse", "collect", "gather",
    "verify", "provide", "deliver", "present", "report", "ship", "setup", "configure",
    "install", "migrate", "refactor", "resolve", "close", "approve", "coordinate", "reach",
    "ping", "assign", "add", "remove", "improve", "optimize", "monitor", "track", "launch",
    "start", "begin", "work", "get", "fill", "sign", "pay", "buy", "print", "translate",
    "record", "edit", "revise", "debug", "patch", "discuss", "prepare", "setup",
}

_HIGH_HINTS = (
    "urgent", "asap", "as soon as possible", "critical", "immediately", "bug", "blocker",
    "outage", "high priority", "top priority", "important", "p1", "right away",
)
_LOW_HINTS = (
    "when possible", "if possible", "no rush", "eventually", "low priority",
    "nice to have", "if time permits", "whenever",
)


def _guess_priority(sentence: str) -> str:
    lowered = sentence.lower()
    if any(h in lowered for h in _HIGH_HINTS):
        return "High"
    if any(h in lowered for h in _LOW_HINTS):
        return "Low"
    return "Medium"


def _split_clauses(sentence: str) -> List[str]:
    """
    Run-on sentence ko todta hai (Chrome live transcription aksar punctuation nahi lagata):
      "Ahmed will fix it by Friday Sara will test it by Monday"
      -> ["Ahmed will fix it by Friday", "Sara will test it by Monday"]
    """
    starts = [m.start() for m in _COMMIT_START_RE.finditer(sentence)]
    if len(starts) <= 1:
        return [sentence]
    pieces, prev = [], 0
    for cut in starts[1:]:
        pieces.append(sentence[prev:cut])
        prev = cut
    pieces.append(sentence[prev:])
    return [p.strip() for p in pieces if p.strip()]


def _clean_assignee(who: str, speaker: str) -> Optional[str]:
    """
    Assignee saaf karta hai.
      * "I"                -> speaker (pata na ho to khaali)
      * we / they / he / she -> khaali (insaan review mein bharega)
      * "Okay Ahmed"       -> "Ahmed" (filler hata do)
      * None               -> yeh insaan hi nahi (It, This, Friday...), sentence skip
    """
    if who == "I":
        return speaker or ""
    parts_out: List[str] = []
    for part in re.split(r"\s+(?:and|&)\s+", who):
        words = part.split()
        while words and words[0].lower() in _FILLER_WORDS:
            words.pop(0)
        if not words:
            continue
        first = words[0].lower()
        if first in ("we", "they", "he", "she"):
            return ""
        if first in _NOT_NAMES:
            return None
        parts_out.append(" ".join(words))
    if not parts_out:
        return None
    return " and ".join(parts_out)


def _clean_action(text: str) -> str:
    t = text.strip()
    t = re.sub(
        r"(?i)\b(?:when possible|if possible|as soon as possible|asap|no rush|eventually|"
        r"low priority|high priority|top priority|if time permits|whenever)\b", "", t,
    )
    t = re.sub(
        r"(?i),?\s*(?:it'?s|it is|this is|that'?s)\s+(?:very\s+)?(?:critical|urgent|important|a blocker)\b.*$",
        "", t,
    )
    t = re.split(r";|\s[-–—]\s", t)[0]
    t = re.sub(
        r"(?i)^(?:(?:also|then|just|really|definitely|probably|please|go ahead and|be able to|"
        r"try to|try and|first)\s+)+", "", t,
    )
    t = re.sub(r"(?i)^to\s+", "", t)
    for _ in range(2):
        t = t.strip(" ,.;:!?-–—")
        t = re.sub(r"(?i)\s+(?:and|but|so|then|or|also)$", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t[0].upper() + t[1:] if t else t


def _find_last_deadline(text: str):
    matches = list(_DEADLINE_RE.finditer(text))
    return matches[-1] if matches else None


def _build_task(clause: str, match, rest: str, assignee: str, ref: date) -> Optional[Task]:
    deadline_raw = ""
    action_text = rest
    strong = False                       # "by/before/until..." = pakka deadline

    dm = _find_last_deadline(rest)
    if dm:
        deadline_raw = dm.group(0)
        strong = bool(_STRONG_DEADLINE_RE.match(deadline_raw))
        action_text = rest[:dm.start()]
        tail = rest[dm.end():].strip()
        if tail and re.match(r"(?i)(?:to|for|with)\b", tail):    # "send invoice by Friday to the client"
            action_text = f"{action_text.strip()} {tail}"
    else:
        dm2 = _find_last_deadline(clause[:match.start()])         # "By Friday, Ahmed will ..."
        if dm2:
            deadline_raw = dm2.group(0)
            strong = bool(_STRONG_DEADLINE_RE.match(deadline_raw))
        else:
            unparsed = list(_UNPARSED_BY_RE.finditer(rest))       # "... by end of sprint"
            if unparsed:
                last = unparsed[-1]
                deadline_raw, strong = last.group("d").strip(), True
                action_text = rest[:last.start()]

    action = _clean_action(action_text)
    words = re.findall(r"[A-Za-z]+", action)
    if not words:
        return None
    if not strong and words[0].lower() not in _ACTION_VERBS:
        return None                      # pakka deadline nahi aur kaam wala verb nahi -> sirf baat-cheet

    return Task(
        task=action,
        assignee=assignee,
        due_date=normalize_deadline(deadline_raw, ref) if deadline_raw else "",
        priority=_guess_priority(clause),
        evidence=re.sub(r"(?i)\s+(?:and|then|also|but)$", "", clause.strip()),
    )


def _extract_from_clause(clause: str, speaker: str, ref: date) -> Optional[Task]:
    for m in _COMMIT_RE.finditer(clause):
        assignee = _clean_assignee(m.group("who"), speaker)
        if assignee is None:
            continue
        task = _build_task(clause, m, m.group("rest"), assignee, ref)
        if task:
            return task
    for pattern in (_ADDRESSEE_RE, _REQUEST_RE):
        m = pattern.search(clause)
        if m:
            assignee = _clean_assignee(m.group("who"), speaker)
            if assignee is not None:
                return _build_task(clause, m, m.group("rest"), assignee, ref)
    return None


def extract_tasks_demo(transcript: str, reference_date: Optional[date] = None) -> List[Task]:
    """
    DEMO MODE (rule-based, no API key):
      transcript -> turns -> sentences -> clauses -> Task objects
    """
    ref = reference_date or date.today()
    tasks: List[Task] = []
    seen = set()
    for turn in parse_transcript(transcript):
        for sentence in _split_sentences(turn.text):
            for clause in _split_clauses(sentence):
                task = _extract_from_clause(clause, turn.speaker, ref)
                if not task:
                    continue
                key = (task.task.lower(), task.assignee.lower())
                if key in seen:
                    continue
                seen.add(key)
                tasks.append(task)
    return tasks


# ==========================================================================
# AI MODE (optional) — OpenAI-compatible API
# ==========================================================================

_SYSTEM_PROMPT = """You extract action items from meeting transcripts.
Return ONLY a JSON array (no markdown, no commentary). Each element must have exactly these fields:
- task: short imperative phrase (e.g. "Fix the login bug")
- assignee: the person's name. If a speaker says "I will ...", use that speaker's name. Empty string if unknown.
- due_date: ISO format YYYY-MM-DD, resolved relative to the meeting date given by the user. Empty string if no deadline is stated.
- priority: one of "high", "medium", "low"
- evidence: the exact sentence from the transcript that this task comes from.
Ignore small talk. Do not invent tasks that were not said."""


def _api_key_available() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY"))


def _parse_ai_json(content: str) -> list:
    """LLM ka jawab JSON list mein badlo. ```json fences aur {"tasks": [...]} dono handle."""
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    data = json.loads(content)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    if not isinstance(data, list):
        raise ValueError("AI response was not a JSON array.")
    return [item for item in data if isinstance(item, dict)]


def extract_tasks_ai(transcript: str, reference_date: Optional[date] = None) -> List[Task]:
    """
    Asli LLM call. Fail hone par exception RAISE karta hai — extract_tasks()
    isko pakad kar wajah frontend tak bhejta hai (chup-chaap fallback nahi).
    """
    from openai import OpenAI

    ref = reference_date or date.today()
    client = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        base_url=os.environ.get("OPENAI_BASE_URL") or None,
        timeout=30,
    )
    response = client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=0,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Meeting date: {ref.isoformat()} ({ref.strftime('%A')})\n\nTranscript:\n{transcript}",
            },
        ],
    )
    raw_items = _parse_ai_json(response.choices[0].message.content or "")

    tasks = []
    for item in raw_items:
        priority = str(item.get("priority") or "Medium").strip().title()
        tasks.append(
            Task(
                task=str(item.get("task") or "").strip(),
                assignee=str(item.get("assignee") or "").strip(),
                # AI kabhi "Friday" jaisa relative deadline deta hai -> yahan bhi ISO banao.
                due_date=normalize_deadline(str(item.get("due_date") or "").strip(), ref),
                priority=priority if priority in ("High", "Medium", "Low") else "Medium",
                evidence=str(item.get("evidence") or "").strip(),
            )
        )
    return tasks


def extract_tasks(
    transcript: str, prefer_ai: bool = False, reference_date: Optional[date] = None
) -> Tuple[List[Task], str, Optional[str]]:
    """
    Main entry point — backend/main.py isko call karta hai.
    Returns: (tasks, mode_used, notice)
        notice = agar AI maanga tha magar demo mode chala, to uski wajah.
    """
    notice = None
    if prefer_ai:
        if not _api_key_available():
            notice = "AI extraction requested but OPENAI_API_KEY is not set on the backend — used demo mode."
        else:
            try:
                return extract_tasks_ai(transcript, reference_date), "ai", None
            except Exception as exc:  # network, auth, bad JSON, ...
                logger.warning("AI extraction failed, falling back to demo mode: %s", exc)
                notice = f"AI extraction failed ({type(exc).__name__}: {exc}) — used demo mode instead."
    return extract_tasks_demo(transcript, reference_date), "demo", notice
