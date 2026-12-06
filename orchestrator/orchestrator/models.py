"""Shared records for one orchestrator run."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Verdict(StrEnum):
    APPLY = "APPLY"
    SKIP = "SKIP"
    UNSURE = "UNSURE"


class ReviewStatus(StrEnum):
    """Muse's verdict. This is not yet the application's resting state."""

    CLEAN = "CLEAN"
    FLAGGED = "FLAGGED"


class ReviewState(StrEnum):
    """Lifecycle of one started application."""

    PENDING_SUBMIT_REVIEW = "PENDING_SUBMIT_REVIEW"
    CLEAN = "CLEAN"
    FLAGGED = "FLAGGED"
    SUBMITTED = "SUBMITTED"
    HELD = "HELD"


@dataclass(frozen=True)
class Question:
    id: str
    kind: str


@dataclass(frozen=True)
class JobPosting:
    id: str
    company: str
    role: str
    location: str
    url: str
    posted_at: datetime
    description: str
    salary_max: int | None
    company_type: str
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class GateDecision:
    job: JobPosting
    verdict: Verdict
    fit: int
    reason: str

    def __post_init__(self) -> None:
        if not 0 <= self.fit <= 100:
            raise ValueError("fit must be between 0 and 100")
        if self.verdict not in Verdict:
            raise ValueError(f"unknown verdict: {self.verdict}")


@dataclass(frozen=True)
class Claim:
    """One credential stated on a tailored draft.

    Omitted fields are silence. A stated field that disagrees with the profile
    is a fabrication. Experience claims leave the degree fields empty, and
    degree claims leave the experience fields empty.
    """

    employer: str | None = None
    title: str | None = None
    start: str | None = None
    end: str | None = None
    degree_school: str | None = None
    degree_name: str | None = None


@dataclass(frozen=True)
class Experience:
    employer: str
    title: str
    start: str
    end: str | None


@dataclass(frozen=True)
class Degree:
    school: str
    name: str


@dataclass(frozen=True)
class Profile:
    experiences: tuple[Experience, ...]
    degrees: tuple[Degree, ...]


@dataclass(frozen=True)
class Draft:
    job: JobPosting
    fit: int
    claims: tuple[Claim, ...]
    answers: tuple[tuple[str, str], ...]
    needs_human: bool
    human_fields: tuple[str, ...]

    @property
    def answer_map(self) -> dict[str, str]:
        return dict(self.answers)


@dataclass(frozen=True)
class Issue:
    claim_index: int
    code: str
    detail: str


@dataclass(frozen=True)
class ReviewResult:
    status: ReviewStatus
    issues: tuple[Issue, ...]
    score: int


@dataclass(frozen=True)
class Skip:
    company: str
    role: str
    location: str
    reason: str


@dataclass(frozen=True)
class Outcome:
    company: str
    role: str
    location: str
    fit: int
    state: ReviewState
    path: tuple[ReviewState, ...]
    notes: tuple[str, ...]
    row_id: str


@dataclass(frozen=True)
class RunResult:
    generated_at: datetime
    window: str
    submitted: tuple[Outcome, ...]
    held: tuple[Outcome, ...]
    skipped: tuple[Skip, ...]
    credits_left: int
    gate_calls: int
    strong_model_calls: int
    report: str
