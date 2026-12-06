"""Freshness ladder: 6h, then 24h, and nothing older than 48h."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from orchestrator.models import JobPosting
from orchestrator.ports import JobSource

RUNS_PER_DAY = 6
PRIMARY_WINDOW = "6h"
FALLBACK_WINDOW = "24h"
MAX_AGE = timedelta(hours=48)
_WINDOWS = {
    PRIMARY_WINDOW: timedelta(hours=6),
    FALLBACK_WINDOW: timedelta(hours=24),
}


@dataclass(frozen=True)
class Rejected:
    job: JobPosting
    reason: str


@dataclass(frozen=True)
class FetchResult:
    accepted: tuple[JobPosting, ...]
    rejected: tuple[Rejected, ...]
    window: str
    fetched_windows: tuple[str, ...]


def collect(source: JobSource, now: datetime, *, min_results: int) -> FetchResult:
    """Fetch the narrow window, and widen once when it is too thin to fill a run.

    The wider response replaces the narrow one. A 24h query is expected to be
    the full day, including anything the 6h query already returned. Rows older
    than 48 hours are rejected no matter which window produced them.
    """

    if min_results < 1:
        raise ValueError("min_results must be >= 1")
    windows = [PRIMARY_WINDOW]
    accepted, rejected = classify(
        source.fetch(PRIMARY_WINDOW),
        now,
        window=_WINDOWS[PRIMARY_WINDOW],
    )
    chosen = PRIMARY_WINDOW
    if len(accepted) < min_results:
        windows.append(FALLBACK_WINDOW)
        accepted, rejected = classify(
            source.fetch(FALLBACK_WINDOW),
            now,
            window=_WINDOWS[FALLBACK_WINDOW],
        )
        chosen = FALLBACK_WINDOW
    return FetchResult(tuple(accepted), tuple(rejected), chosen, tuple(windows))


def classify(
    jobs: list[JobPosting] | tuple[JobPosting, ...],
    now: datetime,
    *,
    window: timedelta,
    max_age: timedelta = MAX_AGE,
) -> tuple[list[JobPosting], list[Rejected]]:
    """Split a payload into postings worth ranking and postings to report as skips."""

    accepted: list[JobPosting] = []
    rejected: list[Rejected] = []
    for job in jobs:
        reason = rejection_reason(job, now, window=window, max_age=max_age)
        if reason is None:
            accepted.append(job)
        else:
            rejected.append(Rejected(job, reason))
    return accepted, rejected


def rejection_reason(
    job: JobPosting,
    now: datetime,
    *,
    window: timedelta,
    max_age: timedelta = MAX_AGE,
) -> str | None:
    """Return a skip reason, or None when the posting may be ranked."""

    if job.posted_at.tzinfo is None or now.tzinfo is None:
        raise ValueError("posted_at and now must be timezone-aware")
    if job.company_type == "staffing_agency":
        return "staffing agency"
    if job.company_type != "employer":
        return "unknown company type"
    age = now - job.posted_at
    if age < timedelta(0):
        return "posted_at is in the future"
    if age > max_age:
        return "older than 48h"
    if age > window:
        return "outside fetch window"
    return None
