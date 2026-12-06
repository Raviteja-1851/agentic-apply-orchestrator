"""One scheduled run: fetch, rank, start the top N, review, submit or hold, report."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from orchestrator.freshness import collect
from orchestrator.models import (
    Draft,
    GateDecision,
    JobPosting,
    Outcome,
    ReviewResult,
    ReviewState,
    ReviewStatus,
    RunResult,
    Skip,
    Verdict,
)
from orchestrator.ports import (
    ApplicationLog,
    Applier,
    Credits,
    Gate,
    JobSource,
    Notifier,
    Reviewer,
    StrongModel,
)
from orchestrator.report import format_report


class LiveModeError(RuntimeError):
    """Raised when a caller asks this reference package to submit for real."""


Fixer = Callable[[Draft, ReviewResult], Draft]


class Orchestrator:
    def __init__(
        self,
        *,
        source: JobSource,
        gate: Gate,
        strong: StrongModel,
        applier: Applier,
        reviewer: Reviewer,
        log: ApplicationLog,
        notifier: Notifier,
        credits: Credits,
        fixer: Fixer,
        now: datetime,
        top_n: int = 10,
        min_results: int = 8,
        dry_run: bool = True,
    ) -> None:
        if top_n < 1:
            raise ValueError("top_n must be >= 1")
        if not dry_run:
            raise LiveModeError("reference package only runs dry; it never contacts a live service")
        self.source = source
        self.gate = gate
        self.strong = strong
        self.applier = applier
        self.reviewer = reviewer
        self.log = log
        self.notifier = notifier
        self.credits = credits
        self.fixer = fixer
        self.now = now
        self.top_n = top_n
        self.min_results = min_results

    def run(self) -> RunResult:
        fetched = collect(self.source, self.now, min_results=self.min_results)
        skipped: list[Skip] = [
            Skip(item.job.company, item.job.role, item.job.location, item.reason)
            for item in fetched.rejected
        ]
        ranked: list[GateDecision] = []
        gate_calls = 0
        strong_calls = 0
        for job in fetched.accepted:
            decision = self._checked(self.gate.evaluate(job), job)
            gate_calls += 1
            if decision.verdict is Verdict.UNSURE:
                decision = self._checked(self.strong.resolve(job), job)
                strong_calls += 1
                if decision.verdict is Verdict.UNSURE:
                    decision = GateDecision(
                        job,
                        Verdict.SKIP,
                        0,
                        "strong model left the posting unresolved",
                    )
            if decision.verdict is Verdict.SKIP:
                skipped.append(Skip(job.company, job.role, job.location, decision.reason))
            elif decision.verdict is Verdict.APPLY:
                ranked.append(decision)
            else:
                raise RuntimeError(f"unexpected verdict after resolution: {decision.verdict}")

        ranked.sort(key=lambda item: (-item.fit, item.job.id))
        for decision in ranked[self.top_n :]:
            skipped.append(
                Skip(
                    decision.job.company,
                    decision.job.role,
                    decision.job.location,
                    "below top-N for this run",
                )
            )

        submitted: list[Outcome] = []
        held: list[Outcome] = []
        for decision in ranked[: self.top_n]:
            draft = self.applier.prepare(decision.job, decision)
            row_id = self.log.record(draft)
            final, path, notes = self._settle(draft)
            outcome = Outcome(
                company=decision.job.company,
                role=decision.job.role,
                location=decision.job.location,
                fit=decision.fit,
                state=path[-1],
                path=path,
                notes=notes,
                row_id=row_id,
            )
            if outcome.state is ReviewState.SUBMITTED:
                self.applier.submit(final)
                submitted.append(outcome)
            elif outcome.state is ReviewState.HELD:
                held.append(outcome)
            else:
                raise RuntimeError(f"run ended in {outcome.state}")

        result = RunResult(
            generated_at=self.now,
            window=fetched.window,
            submitted=tuple(submitted),
            held=tuple(held),
            skipped=tuple(skipped),
            credits_left=self.credits.remaining(),
            gate_calls=gate_calls,
            strong_model_calls=strong_calls,
            report="",
        )
        report = format_report(result)
        delivered = RunResult(
            generated_at=result.generated_at,
            window=result.window,
            submitted=result.submitted,
            held=result.held,
            skipped=result.skipped,
            credits_left=result.credits_left,
            gate_calls=result.gate_calls,
            strong_model_calls=result.strong_model_calls,
            report=report,
        )
        self.notifier.send(report)
        return delivered

    def _settle(self, draft: Draft) -> tuple[Draft, tuple[ReviewState, ...], tuple[str, ...]]:
        path: list[ReviewState] = [ReviewState.PENDING_SUBMIT_REVIEW]
        notes: list[str] = []
        current = draft
        review = self.reviewer.review(current)
        path.append(_status_state(review.status))
        repaired = False
        if review.status is ReviewStatus.FLAGGED:
            notes.append(_flag_note(review))
            current = self.fixer(current, review)
            path.append(ReviewState.PENDING_SUBMIT_REVIEW)
            review = self.reviewer.review(current)
            path.append(_status_state(review.status))
            if review.status is ReviewStatus.FLAGGED:
                notes.append("still flagged after one repair")
                path.append(ReviewState.HELD)
                return current, tuple(path), tuple(notes)
            repaired = True
        if current.needs_human:
            fields = ", ".join(current.human_fields) or "unspecified"
            notes.append(f"needs human: {fields}")
            path.append(ReviewState.HELD)
            return current, tuple(path), tuple(notes)
        if repaired:
            notes.append("fabrication removed before submit")
        path.append(ReviewState.SUBMITTED)
        return current, tuple(path), tuple(notes)

    def _checked(self, decision: GateDecision, job: JobPosting) -> GateDecision:
        if decision.job.id != job.id:
            raise ValueError("gate returned a decision for a different posting")
        return decision


def _status_state(status: ReviewStatus) -> ReviewState:
    if status is ReviewStatus.CLEAN:
        return ReviewState.CLEAN
    return ReviewState.FLAGGED


def _flag_note(review: ReviewResult) -> str:
    codes: list[str] = []
    for issue in review.issues:
        if issue.code not in codes:
            codes.append(issue.code)
    return "flagged: " + ",".join(codes)
