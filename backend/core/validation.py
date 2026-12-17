"""
validation.py — task ke required fields khaali to nahi, check karta hai.
Backend isko approve karne se PEHLE (aur dispatch se pehle bhi) call karta
hai (main.py mein).
"""

from __future__ import annotations
from typing import List
from .extraction import Task, is_iso_date

VALID_PRIORITIES = ("High", "Medium", "Low")
_REQUIRED_TEXT_FIELDS = ("task", "assignee", "due_date", "evidence")


def validate_task(task: Task) -> List[str]:
    problems: List[str] = []
    for field_name in _REQUIRED_TEXT_FIELDS:
        value = getattr(task, field_name, "")
        if not value or not str(value).strip():
            problems.append(f"'{field_name}' is empty.")

    # JSON schema slide: due_date hamesha ISO (YYYY-MM-DD) hona chahiye.
    # "end of sprint" jaisi cheez normalize nahi ho saki -> insaan sahi date daale.
    if task.due_date and task.due_date.strip() and not is_iso_date(task.due_date):
        problems.append(f"'due_date' must be a real date in YYYY-MM-DD format, got '{task.due_date}'.")

    if task.priority not in VALID_PRIORITIES:
        problems.append(f"'priority' must be one of {list(VALID_PRIORITIES)}, got '{task.priority}'.")
    return problems


def is_valid(task: Task) -> bool:
    return len(validate_task(task)) == 0
