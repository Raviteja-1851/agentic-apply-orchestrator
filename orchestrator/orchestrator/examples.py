"""Fictional postings for the dry-run. None of these are real openings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from orchestrator.adapters import MemoryLog, MemoryNotifier, MemorySource, StaticCredits
from orchestrator.freshness import PRIMARY_WINDOW
from orchestrator.models import (
    Claim,
    Degree,
    Draft,
    Experience,
    GateDecision,
    JobPosting,
    Profile,
    Question,
    Verdict,
)
from orchestrator.pipeline import Orchestrator
from orchestrator.rubric import RubricReviewer, repair_draft, truthful_claims
from orchestrator.rules import Policy, answer_form

EXAMPLE_NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

# Word-ish matches so "campaigns" is not treated as the keyword "ai".
_TARGET = (
    re.compile(r"\bai\b"),
    re.compile(r"\bagent\w*"),
    re.compile(r"\bmachine learning\b"),
    re.compile(r"\bllm\b"),
)

_FITS = {
    "job-contoso": 91,
    "job-northwind": 88,
    "job-adventure": 84,
    "job-litware": 62,
}

_QUESTIONS = (
    Question("auth", "work_authorization"),
    Question("pay", "salary"),
    Question("start", "start_date"),
)
_WITH_ATTESTATION = _QUESTIONS + (Question("attest", "attestation"),)

EXAMPLE_PROFILE = Profile(
    experiences=(
        Experience("Example Analytics", "Machine Learning Engineer", "2022-01", "2024-06"),
        Experience("Example Robotics", "AI Engineer", "2024-07", None),
    ),
    degrees=(Degree("Example State University", "B.S. Computer Science"),),
)
EXAMPLE_POLICY = Policy(work_authorized=True, salary_margin=5, start_offset_days=14)
FAKE_DEGREE = Claim(degree_school="Fictional Institute", degree_name="Ph.D. Machine Learning")

_CONTOSO = (
    "Build and evaluate agentic workflows for internal support tools. The team ships "
    "LLM features with tracing, offline tests, and human review on irreversible actions."
)
_NORTHWIND = (
    "Design AI tooling for search and ranking. You will productionize evaluation sets, "
    "monitor quality, and partner with the platform group on reliable model calls."
)
_ADVENTURE = (
    "Machine learning engineer role focused on retrieval and evaluation. The team "
    "maintains offline tests and ships model-backed features behind human review."
)
_LITWARE = (
    "AI engineer role on a product team. You will wire model calls into existing "
    "services and keep an evaluation set next to each release."
)
_GRAPHIC = (
    "Brand campaigns, print layout, and retail packaging for a consumer label. The "
    "team works with illustrators and a seasonal photo studio on each catalog."
)


def _job(
    job_id: str,
    company: str,
    role: str,
    location: str,
    hours_ago: int,
    description: str,
    *,
    company_type: str = "employer",
    questions: tuple[Question, ...] | None = None,
) -> JobPosting:
    return JobPosting(
        id=job_id,
        company=company,
        role=role,
        location=location,
        url=f"https://jobs.example.com/{job_id}",
        posted_at=EXAMPLE_NOW - timedelta(hours=hours_ago),
        description=description,
        salary_max=100,
        company_type=company_type,
        questions=_QUESTIONS if questions is None else questions,
    )


EXAMPLE_JOBS: tuple[JobPosting, ...] = (
    _job("job-contoso", "Contoso Systems", "Agentic AI Engineer", "Remote, US", 2, _CONTOSO),
    _job("job-northwind", "Northwind Labs", "AI Engineer", "Austin, TX", 3, _NORTHWIND),
    _job(
        "job-adventure",
        "Adventure Works",
        "Machine Learning Engineer",
        "Chicago, IL",
        1,
        _ADVENTURE,
        questions=_WITH_ATTESTATION,
    ),
    _job("job-litware", "Litware", "AI Engineer", "Remote, US", 4, _LITWARE),
    _job(
        "job-fabrikam",
        "Fabrikam Staffing",
        "AI Engineer",
        "Remote, US",
        2,
        _CONTOSO,
        company_type="staffing_agency",
    ),
    _job("job-old", "Old Posting Co", "AI Engineer", "Remote, US", 60, _NORTHWIND),
    _job("job-thin", "Thin Description Co", "AI Engineer", "Remote, US", 2, "AI role."),
    _job("job-graphic", "Graphic Studio", "Graphic Designer", "Seattle, WA", 2, _GRAPHIC),
)


class ExampleGate:
    """Stand-in for Jev: short text is UNSURE, off-target roles are SKIP, the rest APPLY."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def evaluate(self, job: JobPosting) -> GateDecision:
        self.seen.append(job.id)
        if job.company_type == "staffing_agency":
            return GateDecision(job, Verdict.SKIP, 0, "staffing agency")
        if len(job.description.strip()) < 80:
            return GateDecision(job, Verdict.UNSURE, 0, "posting text too short to judge")
        haystack = f"{job.role} {job.description}".casefold()
        if not any(pattern.search(haystack) for pattern in _TARGET):
            return GateDecision(job, Verdict.SKIP, 0, "role outside target")
        return GateDecision(
            job,
            Verdict.APPLY,
            _FITS.get(job.id, 75),
            "matches target role keywords",
        )


class ExampleStrong:
    """Reads only the postings the cheap gate refused to decide."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def resolve(self, job: JobPosting) -> GateDecision:
        self.seen.append(job.id)
        haystack = job.description.casefold()
        if "agent" in haystack or "llm" in haystack:
            return GateDecision(job, Verdict.APPLY, 80, "strong model found agentic scope")
        return GateDecision(job, Verdict.SKIP, 0, "no concrete overlap after the strong-model read")


class ExampleApplier:
    """Builds a truthful draft, with one optional fixture claim so the dry-run can flag it."""

    def __init__(self, injections: dict[str, Claim] | None = None) -> None:
        self.injections = injections or {}
        self.submitted: list[str] = []

    def prepare(self, job: JobPosting, decision: GateDecision) -> Draft:
        form = answer_form(job, EXAMPLE_POLICY, EXAMPLE_NOW)
        claims = list(truthful_claims(EXAMPLE_PROFILE))
        extra = self.injections.get(job.id)
        if extra is not None:
            claims.append(extra)
        return Draft(
            job=job,
            fit=decision.fit,
            claims=tuple(claims),
            answers=form.answers,
            needs_human=form.needs_human,
            human_fields=form.human_fields,
        )

    def submit(self, draft: Draft) -> None:
        self.submitted.append(draft.job.id)


@dataclass
class ExampleBundle:
    orchestrator: Orchestrator
    source: MemorySource
    gate: ExampleGate
    strong: ExampleStrong
    applier: ExampleApplier
    log: MemoryLog
    notifier: MemoryNotifier


def build_example() -> ExampleBundle:
    source = MemorySource({PRIMARY_WINDOW: list(EXAMPLE_JOBS), "24h": []})
    gate = ExampleGate()
    strong = ExampleStrong()
    applier = ExampleApplier({"job-contoso": FAKE_DEGREE})
    log = MemoryLog()
    notifier = MemoryNotifier()
    reviewer = RubricReviewer(EXAMPLE_PROFILE)
    orchestrator = Orchestrator(
        source=source,
        gate=gate,
        strong=strong,
        applier=applier,
        reviewer=reviewer,
        log=log,
        notifier=notifier,
        credits=StaticCredits(40),
        fixer=lambda draft, review: repair_draft(EXAMPLE_PROFILE, draft, review),
        now=EXAMPLE_NOW,
        top_n=3,
        min_results=4,
        dry_run=True,
    )
    return ExampleBundle(orchestrator, source, gate, strong, applier, log, notifier)
