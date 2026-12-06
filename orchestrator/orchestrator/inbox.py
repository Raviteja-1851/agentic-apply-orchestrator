"""Inbox alert policy.

The production watcher reads the mailbox on its own loop. This module is the
decision it is allowed to make: alert on an interview, an assessment, a
recruiter reply, or an offer, and stay quiet for everything else.

Pass joined subject and body text. Do not pass addresses.
"""

from __future__ import annotations

ALERT_CATEGORIES = frozenset({"interview", "assessment", "recruiter_reply", "offer"})

# First match wins, so a note that names two events keeps the one that needs action.
_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("offer", ("offer letter", "we are pleased to offer", "job offer")),
    ("assessment", ("assessment", "coding challenge", "take-home", "take home")),
    ("interview", ("interview", "phone screen", "onsite", "on-site")),
    ("recruiter_reply", ("recruiter", "talent acquisition")),
)


def classify_message(text: str) -> str:
    """Return an alert category, or `other`."""

    lowered = text.casefold()
    for category, needles in _RULES:
        if any(needle in lowered for needle in needles):
            return category
    return "other"


def should_alert(category: str) -> bool:
    return category in ALERT_CATEGORIES
