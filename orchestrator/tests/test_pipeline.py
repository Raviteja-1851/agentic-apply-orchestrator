from datetime import timedelta

import pytest

from orchestrator.adapters import (
    MapApplier,
    MemoryLog,
    MemoryNotifier,
    MemorySource,
    ScriptedGate,
    ScriptedStrong,
    StaticCredits,
)
from orchestrator.models import (
    Claim,
    GateDecision,
    Issue,
    ReviewResult,
    ReviewState,
    ReviewStatus,
    Verdict,
)
from orchestrator.pipeline import LiveModeError, Orchestrator
from orchestrator.rubric import RubricReviewer, repair_draft, truthful_claims
from tests.helpers import NOW, make_draft, make_job
from tests.test_rubric import PROFILE


class SequenceReviewer:
    def __init__(self, results: list[ReviewResult]) -> None:
        self.results = results

    def review(self, draft):
        return self.results.pop(0)


def _no_repair(draft, review):
    raise AssertionError("clean drafts are not repaired")


def _run(*, jobs, gate, strong, drafts, reviewer, fixer, top_n=10, min_results=1):
    source = MemorySource({"6h": jobs, "24h": []})
    applier = MapApplier(drafts)
    log = MemoryLog()
    notifier = MemoryNotifier()
    orchestrator = Orchestrator(
        source=source,
        gate=gate,
        strong=strong,
        applier=applier,
        reviewer=reviewer,
        log=log,
        notifier=notifier,
        credits=StaticCredits(7),
        fixer=fixer,
        now=NOW,
        top_n=top_n,
        min_results=min_results,
        dry_run=True,
    )
    return orchestrator.run(), applier, log, notifier, gate, strong


def test_live_mode_is_refused():
    with pytest.raises(LiveModeError):
        Orchestrator(
            source=None,  # type: ignore[arg-type]
            gate=None,  # type: ignore[arg-type]
            strong=None,  # type: ignore[arg-type]
            applier=None,  # type: ignore[arg-type]
            reviewer=None,  # type: ignore[arg-type]
            log=None,  # type: ignore[arg-type]
            notifier=None,  # type: ignore[arg-type]
            credits=None,  # type: ignore[arg-type]
            fixer=None,  # type: ignore[arg-type]
            now=NOW,
            dry_run=False,
        )


def test_only_unsure_reaches_the_strong_model_and_top_n_is_enforced():
    jobs = [
        make_job(id="apply-high", company="High Co"),
        make_job(id="apply-low", company="Low Co"),
        make_job(id="skip-me", company="Skip Co"),
        make_job(id="unsure", company="Unsure Co"),
    ]
    gate = ScriptedGate(
        {
            "apply-high": (Verdict.APPLY, 90, "matches"),
            "apply-low": (Verdict.APPLY, 40, "matches"),
            "skip-me": (Verdict.SKIP, 0, "role outside target"),
            "unsure": (Verdict.UNSURE, 0, "too short"),
        }
    )
    strong = ScriptedStrong({"unsure": (Verdict.SKIP, 0, "no overlap")})
    drafts = {job.id: make_draft(job) for job in jobs}
    reviewer = SequenceReviewer([ReviewResult(ReviewStatus.CLEAN, (), 80)])
    result, applier, log, notifier, _, _ = _run(
        jobs=jobs,
        gate=gate,
        strong=strong,
        drafts=drafts,
        reviewer=reviewer,
        fixer=lambda draft, review: draft,
        top_n=1,
    )
    assert strong.seen == ["unsure"]
    assert applier.submitted == ["apply-high"]
    assert [row[0] for row in log.rows] == ["row-apply-high"]
    assert result.submitted[0].path == (
        ReviewState.PENDING_SUBMIT_REVIEW,
        ReviewState.CLEAN,
        ReviewState.SUBMITTED,
    )
    assert result.credits_left == 7
    assert result.gate_calls == 4
    assert result.strong_model_calls == 1
    assert notifier.reports == [result.report]
    reasons = {skip.company: skip.reason for skip in result.skipped}
    assert reasons["Low Co"] == "below top-N for this run"
    assert reasons["Skip Co"] == "role outside target"
    assert reasons["Unsure Co"] == "no overlap"


def test_agency_and_stale_postings_never_reach_the_gate():
    fresh = make_job(id="fresh", company="Fresh Co")
    agency = make_job(id="agency", company="Agency Co", company_type="staffing_agency")
    old = make_job(id="old", company="Old Co", posted_at=NOW - timedelta(hours=60))
    gate = ScriptedGate({"fresh": (Verdict.APPLY, 70, "matches")})
    strong = ScriptedStrong({})
    result, _, _, _, seen_gate, seen_strong = _run(
        jobs=[fresh, agency, old],
        gate=gate,
        strong=strong,
        drafts={"fresh": make_draft(fresh)},
        reviewer=SequenceReviewer([ReviewResult(ReviewStatus.CLEAN, (), 80)]),
        fixer=_no_repair,
    )
    assert seen_gate.seen == ["fresh"]
    assert seen_strong.seen == []
    reasons = {skip.company: skip.reason for skip in result.skipped}
    assert reasons == {"Agency Co": "staffing agency", "Old Co": "older than 48h"}


def test_human_fields_hold_a_clean_draft():
    job = make_job(id="hold", company="Hold Co")
    draft = make_draft(job, needs_human=True, human_fields=("attestation",))
    result, applier, log, _, _, _ = _run(
        jobs=[job],
        gate=ScriptedGate({"hold": (Verdict.APPLY, 84, "matches")}),
        strong=ScriptedStrong({}),
        drafts={"hold": draft},
        reviewer=SequenceReviewer([ReviewResult(ReviewStatus.CLEAN, (), 80)]),
        fixer=_no_repair,
    )
    assert applier.submitted == []
    assert log.rows[0][0] == "row-hold"
    outcome = result.held[0]
    assert outcome.state is ReviewState.HELD
    assert outcome.path == (
        ReviewState.PENDING_SUBMIT_REVIEW,
        ReviewState.CLEAN,
        ReviewState.HELD,
    )
    assert outcome.notes == ("needs human: attestation",)


def test_flagged_draft_is_repaired_once_and_then_submitted():
    job = make_job(id="fix", company="Fix Co")
    fake = Claim(degree_school="Fictional Institute", degree_name="Ph.D. Machine Learning")
    draft = make_draft(job, claims=truthful_claims(PROFILE) + (fake,))
    result, applier, _, _, _, _ = _run(
        jobs=[job],
        gate=ScriptedGate({"fix": (Verdict.APPLY, 91, "matches")}),
        strong=ScriptedStrong({}),
        drafts={"fix": draft},
        reviewer=RubricReviewer(PROFILE),
        fixer=lambda current, review: repair_draft(PROFILE, current, review),
    )
    assert applier.submitted == ["fix"]
    outcome = result.submitted[0]
    assert outcome.path == (
        ReviewState.PENDING_SUBMIT_REVIEW,
        ReviewState.FLAGGED,
        ReviewState.PENDING_SUBMIT_REVIEW,
        ReviewState.CLEAN,
        ReviewState.SUBMITTED,
    )
    assert "flagged: fake_degree" in outcome.notes
    assert "fabrication removed before submit" in outcome.notes


def test_a_draft_that_stays_flagged_is_held():
    job = make_job(id="stuck", company="Stuck Co")
    flagged = ReviewResult(
        ReviewStatus.FLAGGED,
        (Issue(0, "fake_degree", "degree is not on the profile"),),
        1,
    )
    result, applier, _, _, _, _ = _run(
        jobs=[job],
        gate=ScriptedGate({"stuck": (Verdict.APPLY, 50, "matches")}),
        strong=ScriptedStrong({}),
        drafts={"stuck": make_draft(job, claims=(Claim(employer="Nope"),))},
        reviewer=SequenceReviewer([flagged, flagged]),
        fixer=lambda draft, review: draft,
    )
    assert applier.submitted == []
    outcome = result.held[0]
    assert outcome.path[-1] is ReviewState.HELD
    assert outcome.path.count(ReviewState.FLAGGED) == 2
    assert "still flagged after one repair" in outcome.notes


def test_unresolved_strong_model_result_becomes_a_skip():
    job = make_job(id="unsure", company="Unsure Co")
    gate = ScriptedGate({"unsure": (Verdict.UNSURE, 0, "too short")})
    strong = ScriptedStrong({"unsure": (Verdict.UNSURE, 0, "still unsure")})
    result, applier, _, _, _, _ = _run(
        jobs=[job],
        gate=gate,
        strong=strong,
        drafts={},
        reviewer=SequenceReviewer([]),
        fixer=lambda draft, review: draft,
    )
    assert applier.submitted == []
    assert result.skipped[0].reason == "strong model left the posting unresolved"


def test_a_swapped_posting_is_rejected():
    job = make_job(id="real")
    other = make_job(id="other")

    class BadGate:
        def evaluate(self, posting):
            return GateDecision(other, Verdict.APPLY, 10, "swapped")

    with pytest.raises(ValueError, match="different posting"):
        _run(
            jobs=[job],
            gate=BadGate(),
            strong=ScriptedStrong({}),
            drafts={},
            reviewer=SequenceReviewer([]),
            fixer=lambda draft, review: draft,
        )
