"""Transcript segmentation + naye extraction patterns (VTT/SRT, live-mic run-on lines, requests)."""
from datetime import date

import pytest

from core.extraction import extract_tasks_demo, parse_transcript

REF = date(2026, 12, 3)   # Thursday


def _rows(text):
    return [(t.assignee, t.task, t.due_date) for t in extract_tasks_demo(text, REF)]


# ---------------------------------------------------------------- segmentation
def test_parse_plain_speaker_and_timestamp():
    turns = parse_transcript("[00:00:20] Ahmed: I'll fix it by Friday.\n00:01:05 Sara: Okay.")
    assert [(t.speaker, t.timestamp) for t in turns] == [("Ahmed", "00:00:20"), ("Sara", "00:01:05")]


def test_parse_webvtt_with_cues_and_voice_tags():
    vtt = (
        "WEBVTT\n\nNOTE comment\n\n1\n00:00:01.000 --> 00:00:05.000\nAhmed: I will fix the login bug by Friday.\n\n"
        "2\n00:00:06.000 --> 00:00:09.000\n<v Sara>I'll send the <b>report</b> tomorrow.</v>\n"
    )
    turns = parse_transcript(vtt)
    assert [(t.speaker, t.text) for t in turns] == [
        ("Ahmed", "I will fix the login bug by Friday."),
        ("Sara", "I'll send the report tomorrow."),
    ]


def test_parse_srt():
    srt = "1\n00:00:01,000 --> 00:00:04,000\nAli: I will test it by Wednesday.\n"
    assert [(t.speaker, t.text) for t in parse_transcript(srt)] == [("Ali", "I will test it by Wednesday.")]


def test_action_item_label_is_not_a_speaker():
    turns = parse_transcript("Action item: Ahmed will fix the bug by Friday.")
    assert turns[0].speaker == ""


def test_vtt_end_to_end():
    vtt = (
        "WEBVTT\n\n1\n00:00:06.000 --> 00:00:10.000\nAhmed: I will fix the login bug by Friday.\n\n"
        "2\n00:00:11.000 --> 00:00:15.000\n<v Sara>I'll prepare the slides by Monday.</v>\n"
    )
    assert _rows(vtt) == [
        ("Ahmed", "Fix the login bug", "2026-12-04"),
        ("Sara", "Prepare the slides", "2026-12-07"),
    ]


# ---------------------------------------------------------------- live-mic style
def test_run_on_sentence_is_split_into_separate_tasks():
    text = "Ahmed will fix the bug by Friday Sara will prepare the slides by Monday and Ali will test it by Wednesday"
    assert _rows(text) == [
        ("Ahmed", "Fix the bug", "2026-12-04"),
        ("Sara", "Prepare the slides", "2026-12-07"),
        ("Ali", "Test it", "2026-12-09"),
    ]


def test_weekday_after_a_name_is_not_part_of_the_name():
    # "Friday Sara" ko ek naam nahi samajhna chahiye
    rows = _rows("Ahmed will fix the bug by Friday Sara will test it by Monday")
    assert [r[0] for r in rows] == ["Ahmed", "Sara"]


# ---------------------------------------------------------------- patterns
def test_request_pattern():
    assert _rows("Sara, can you prepare the slides by Monday?") == [("Sara", "Prepare the slides", "2026-12-07")]


def test_multiple_assignees():
    out = _rows("Ahmed and Sara will review the contract before 2026-12-30.")
    assert out == [("Ahmed and Sara", "Review the contract", "2026-12-30")]


def test_deadline_before_the_person():
    assert _rows("By Thursday, Noor will finish the design.") == [("Noor", "Finish the design", "2026-12-10")]


def test_by_the_end_of_the_week():
    assert _rows("Noor will send the notes by the end of the week.") == [("Noor", "Send the notes", "2026-12-04")]


def test_task_without_deadline_is_extracted_but_has_empty_due_date():
    # insaan review mein date bharega (validation approve rokegi)
    out = _rows("Usman has to prepare the marketing report when possible.")
    assert out == [("Usman", "Prepare the marketing report", "")]


@pytest.mark.parametrize("text", [
    "Ahmed will join us on Friday.",          # 'on Friday' pakka deadline nahi + kaam wala verb nahi
    "It will take a long time.",
    "Friday will be the deadline.",
    "That should be fine by Monday.",
    "Good morning everyone.",
])
def test_small_talk_is_ignored(text):
    assert _rows(text) == []


def test_bare_deadline_with_action_verb():
    assert _rows("Sara will send the report tomorrow.") == [("Sara", "Send the report", "2026-12-04")]


def test_duplicates_are_removed():
    assert len(_rows("Ahmed will fix the bug by Friday.\nAhmed will fix the bug by Friday.")) == 1
