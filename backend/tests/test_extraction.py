from datetime import date

import pytest

from core.extraction import extract_tasks_demo, normalize_deadline, extract_tasks

# Fixed reference date (Thursday) taake tests har din same result dein.
REF = date(2026, 12, 3)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Friday", "2026-12-04"),
        ("friday", "2026-12-04"),
        ("Thursday", "2026-12-10"),          # aaj hi Thursday -> agla hafta
        ("next Monday", "2026-12-14"),
        ("this Friday", "2026-12-04"),
        ("today", "2026-12-03"),
        ("tomorrow", "2026-12-04"),
        ("end of day", "2026-12-03"),
        ("end of week", "2026-12-04"),
        ("the end of the week", "2026-12-04"),
        ("next week", "2026-12-07"),
        ("end of month", "2026-12-31"),
        ("in 3 days", "2026-12-06"),
        ("in 2 weeks", "2026-12-17"),
        ("December 15", "2026-12-15"),
        ("Dec 15th", "2026-12-15"),
        ("15 December", "2026-12-15"),
        ("January 5", "2027-01-05"),          # guzar chuka month -> agla saal
        ("March 1, 2027", "2027-03-01"),
        ("2026-10-05", "2026-10-05"),
        ("end of sprint", "end of sprint"),   # samajh nahi aaya -> as-is
        ("February 30", "February 30"),       # invalid date -> as-is
    ],
)
def test_normalize_deadline(raw, expected):
    assert normalize_deadline(raw, REF) == expected


def _summary(transcript):
    return [(t.assignee, t.task, t.due_date, t.priority) for t in extract_tasks_demo(transcript, REF)]


def test_sample_transcript():
    out = _summary(
        "Ahmed will fix the login bug by Friday.\n"
        "Sara will prepare the presentation by Monday.\n"
        "Ali will review the project report by Wednesday."
    )
    assert out == [
        ("Ahmed", "Fix the login bug", "2026-12-04", "High"),
        ("Sara", "Prepare the presentation", "2026-12-07", "Medium"),
        ("Ali", "Review the project report", "2026-12-09", "Medium"),
    ]


def test_lines_without_full_stops_are_separate_tasks():
    out = _summary("Ahmed will fix the login bug by Friday\nSara will prepare the slides by Monday")
    assert [o[0] for o in out] == ["Ahmed", "Sara"]


def test_pronouns_are_not_used_as_names():
    out = _summary("We will discuss pricing by Friday. They should call the vendor by Monday.")
    assert [o[0] for o in out] == ["", ""]  # khaali -> human review bharega


def test_speaker_label_resolves_I():
    out = _summary("[00:01:12] Noor: I will send the minutes by tomorrow.")
    assert out == [("Noor", "Send the minutes", "2026-12-04", "Medium")]


def test_addressee_resolves_you():
    out = _summary("Ahmed: Sara, you should update the docs by next Monday.")
    assert out[0][:3] == ("Sara", "Update the docs", "2026-12-14")


def test_iso_deadline_and_trailing_clause():
    assert _summary("Sara will ship the release by 2026-12-10.")[0][2] == "2026-12-10"
    out = _summary("Ahmed will fix the outage by Friday, it's urgent.")
    assert out == [("Ahmed", "Fix the outage", "2026-12-04", "High")]


def test_filler_words_stripped_from_name():
    assert _summary("Okay so Ahmed will update the roadmap by end of week.")[0][0] == "Ahmed"
    assert _summary("Then Sara will email the client by Friday.")[0][0] == "Sara"


def test_low_priority_hint():
    assert _summary("Ali will clean up the wiki by next week, no rush.")[0][3] == "Low"


def test_non_action_sentences_ignored():
    assert _summary("Good morning everyone. The demo went well.") == []


def test_ai_requested_without_key_falls_back_with_notice(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    tasks, mode, notice = extract_tasks("Ahmed will fix it by Friday.", prefer_ai=True, reference_date=REF)
    assert mode == "demo" and len(tasks) == 1
    assert "OPENAI_API_KEY" in notice
