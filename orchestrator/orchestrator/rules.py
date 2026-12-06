"""Form answers the orchestrator may fill, and the questions it must hold.

Work authorization is an operator-supplied fact. Salary is the posting maximum
minus a configured margin. A legal attestation, a signature, or a reference
request is left for a person. Unknown questions are held too: the runner does
not invent an answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from orchestrator.models import JobPosting

HUMAN_KINDS = frozenset({"signature", "attestation", "reference"})


@dataclass(frozen=True)
class Policy:
    work_authorized: bool
    salary_margin: int
    start_offset_days: int = 14

    def __post_init__(self) -> None:
        if self.salary_margin < 0:
            raise ValueError("salary_margin must be >= 0")
        if self.start_offset_days < 0:
            raise ValueError("start_offset_days must be >= 0")


@dataclass(frozen=True)
class FormResult:
    answers: tuple[tuple[str, str], ...]
    human_fields: tuple[str, ...]

    @property
    def needs_human(self) -> bool:
        return bool(self.human_fields)

    @property
    def answer_map(self) -> dict[str, str]:
        return dict(self.answers)


def answer_form(job: JobPosting, policy: Policy, today: datetime) -> FormResult:
    """Fill every question the policy covers. Hold the rest."""

    if today.tzinfo is None:
        raise ValueError("today must be timezone-aware")
    answers: list[tuple[str, str]] = []
    human: list[str] = []
    for question in job.questions:
        if question.kind in HUMAN_KINDS or question.kind not in {
            "work_authorization",
            "salary",
            "start_date",
        }:
            _hold(human, question.kind)
            continue
        if question.kind == "work_authorization":
            answers.append((question.id, "Yes" if policy.work_authorized else "No"))
        elif question.kind == "salary":
            amount = _salary(job, policy)
            if amount is None:
                _hold(human, question.kind)
            else:
                answers.append((question.id, str(amount)))
        else:
            start = (today + timedelta(days=policy.start_offset_days)).date().isoformat()
            answers.append((question.id, start))
    return FormResult(tuple(answers), tuple(human))


def _salary(job: JobPosting, policy: Policy) -> int | None:
    if job.salary_max is None:
        return None
    amount = job.salary_max - policy.salary_margin
    if amount < 0:
        return None
    return amount


def _hold(human: list[str], kind: str) -> None:
    if kind not in human:
        human.append(kind)
