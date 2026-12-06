"""Shared fixtures for orchestrator tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from orchestrator.models import Draft, JobPosting, Question

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def make_job(**overrides: object) -> JobPosting:
    base: dict[str, object] = {
        "id": "job-1",
        "company": "Northwind Labs",
        "role": "AI Engineer",
        "location": "Remote, US",
        "url": "https://jobs.example.com/job-1",
        "posted_at": NOW - timedelta(hours=1),
        "description": "x" * 120,
        "salary_max": 100,
        "company_type": "employer",
        "questions": (),
    }
    base.update(overrides)
    return JobPosting(**base)  # type: ignore[arg-type]


def make_draft(job: JobPosting | None = None, **overrides: object) -> Draft:
    posting = job or make_job()
    base: dict[str, object] = {
        "job": posting,
        "fit": 80,
        "claims": (),
        "answers": (),
        "needs_human": False,
        "human_fields": (),
    }
    base.update(overrides)
    return Draft(**base)  # type: ignore[arg-type]


def questions(*kinds: str) -> tuple[Question, ...]:
    return tuple(Question(kind, kind) for kind in kinds)
