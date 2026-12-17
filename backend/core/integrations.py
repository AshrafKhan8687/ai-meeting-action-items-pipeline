"""
integrations.py — Trello/Notion/Slack ke FAKE (mocked) responses.
Koi real internet call NAHI hoti — sirf realistic-looking JSON wapas hota hai.
"""

from __future__ import annotations
import random
import string
from datetime import datetime, timezone
from .extraction import Task


def _fake_id(prefix: str, length: int = 8) -> str:
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=length))
    return f"{prefix}_{suffix}"


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def send_to_trello(task: Task) -> dict:
    return {
        "tool": "Trello", "mocked": True,
        "message": "Trello card created successfully. (simulated)",
        "details": {
            "card_id": _fake_id("card"), "list": "To Do", "title": task.task,
            "assignee": task.assignee, "due_date": task.due_date,
            "labels": [task.priority], "created_at": _timestamp(),
        },
    }


def send_to_notion(task: Task) -> dict:
    return {
        "tool": "Notion", "mocked": True,
        "message": "Notion database item created successfully. (simulated)",
        "details": {
            "page_id": _fake_id("page"), "database": "Tasks",
            "properties": {
                "Task": task.task, "Assignee": task.assignee,
                "Due date": task.due_date, "Priority": task.priority,
                "Evidence": task.evidence,
            },
            "created_at": _timestamp(),
        },
    }


def send_to_slack(task: Task) -> dict:
    return {
        "tool": "Slack", "mocked": True,
        "message": "Slack notification posted successfully. (simulated)",
        "details": {
            "message_id": _fake_id("msg"), "channel": "#project-tasks",
            "text": (
                f":white_check_mark: New task assigned to *{task.assignee}*: "
                f"\"{task.task}\" (due {task.due_date}, priority: {task.priority})"
            ),
            "posted_at": _timestamp(),
        },
    }


DISPATCHERS = {"Trello": send_to_trello, "Notion": send_to_notion, "Slack": send_to_slack}
