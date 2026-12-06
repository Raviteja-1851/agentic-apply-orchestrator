"""Pluggable edges of one run. Production binds these to APIs; tests bind fakes."""

from __future__ import annotations

from typing import Protocol

from orchestrator.models import Draft, GateDecision, JobPosting, ReviewResult


class JobSource(Protocol):
    """Targeted job-search API. `window` is `6h` or `24h`."""

    def fetch(self, window: str) -> list[JobPosting]:
        """Return postings for that window. The caller drops agencies and stale rows."""


class Gate(Protocol):
    """Cheap ranker (Jev). APPLY and SKIP are final; UNSURE is the only escalation."""

    def evaluate(self, job: JobPosting) -> GateDecision:
        """Rank one posting."""


class StrongModel(Protocol):
    """Expensive orchestrator model. It only sees postings the gate marked UNSURE."""

    def resolve(self, job: JobPosting) -> GateDecision:
        """Return APPLY or SKIP. A second UNSURE is treated as SKIP."""


class Applier(Protocol):
    """Auto-apply service, reached through its MCP connector."""

    def prepare(self, job: JobPosting, decision: GateDecision) -> Draft:
        """Tailor from the profile and fill answers. Leave the application unsubmitted."""

    def submit(self, draft: Draft) -> None:
        """Submit a draft that passed review and needs no human."""


class Reviewer(Protocol):
    """Muse. Scores the draft and blocks only clear fabrications."""

    def review(self, draft: Draft) -> ReviewResult:
        """Return CLEAN or FLAGGED."""


class ApplicationLog(Protocol):
    """Notion database row created when an application is started."""

    def record(self, draft: Draft) -> str:
        """Persist the started application and return the row id."""


class Notifier(Protocol):
    """Where the run report goes (chat, mail, or a log)."""

    def send(self, report: str) -> None:
        """Deliver one finished report."""


class Credits(Protocol):
    """Remaining auto-apply credits, read once at the end of the run."""

    def remaining(self) -> int:
        """Return the balance still available after this run's starts."""
