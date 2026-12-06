"""In-memory bindings shared by the dry-run and the tests."""

from __future__ import annotations

from orchestrator.models import Draft, GateDecision, JobPosting, Verdict


class MemorySource:
    def __init__(self, windows: dict[str, list[JobPosting]]) -> None:
        self.windows = windows
        self.calls: list[str] = []

    def fetch(self, window: str) -> list[JobPosting]:
        self.calls.append(window)
        return list(self.windows[window])


class ScriptedGate:
    def __init__(self, decisions: dict[str, tuple[Verdict, int, str]]) -> None:
        self.decisions = decisions
        self.seen: list[str] = []

    def evaluate(self, job: JobPosting) -> GateDecision:
        self.seen.append(job.id)
        verdict, fit, reason = self.decisions[job.id]
        return GateDecision(job, verdict, fit, reason)


class ScriptedStrong:
    def __init__(self, decisions: dict[str, tuple[Verdict, int, str]]) -> None:
        self.decisions = decisions
        self.seen: list[str] = []

    def resolve(self, job: JobPosting) -> GateDecision:
        self.seen.append(job.id)
        verdict, fit, reason = self.decisions[job.id]
        return GateDecision(job, verdict, fit, reason)


class MapApplier:
    def __init__(self, drafts: dict[str, Draft]) -> None:
        self.drafts = drafts
        self.submitted: list[str] = []

    def prepare(self, job: JobPosting, decision: GateDecision) -> Draft:
        return self.drafts[job.id]

    def submit(self, draft: Draft) -> None:
        self.submitted.append(draft.job.id)


class MemoryLog:
    def __init__(self) -> None:
        self.rows: list[tuple[str, Draft]] = []

    def record(self, draft: Draft) -> str:
        row_id = f"row-{draft.job.id}"
        self.rows.append((row_id, draft))
        return row_id


class MemoryNotifier:
    def __init__(self) -> None:
        self.reports: list[str] = []

    def send(self, report: str) -> None:
        self.reports.append(report)


class StaticCredits:
    def __init__(self, balance: int) -> None:
        self.balance = balance

    def remaining(self) -> int:
        return self.balance
