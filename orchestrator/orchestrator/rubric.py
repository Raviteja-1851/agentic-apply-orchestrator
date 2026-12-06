"""Review rubric used in place of Muse when running the reference pipeline.

The score is keyword overlap between the posting and the profile. It is
reported and it does not block. The block list is exact and short: a stated
employer, title, date, or degree that is not on the profile.
"""

from __future__ import annotations

from dataclasses import replace

from orchestrator.models import (
    Claim,
    Draft,
    Experience,
    Issue,
    Profile,
    ReviewResult,
    ReviewStatus,
)

FAKE_EMPLOYER = "fake_employer"
CHANGED_TITLE = "changed_title"
CHANGED_DATES = "changed_dates"
FAKE_DEGREE = "fake_degree"

_KEYWORDS = ("ai", "agent", "machine learning", "llm", "python")


def truthful_claims(profile: Profile) -> tuple[Claim, ...]:
    """Claims copied from the profile. Tailoring starts here and may only omit."""

    experience = tuple(
        Claim(employer=item.employer, title=item.title, start=item.start, end=item.end)
        for item in profile.experiences
    )
    degrees = tuple(
        Claim(degree_school=item.school, degree_name=item.name) for item in profile.degrees
    )
    return experience + degrees


class RubricReviewer:
    """In-process stand-in for Muse. Production Muse is a separate agent."""

    def __init__(self, profile: Profile) -> None:
        self.profile = profile

    def review(self, draft: Draft) -> ReviewResult:
        return review_draft(self.profile, draft)


def review_draft(profile: Profile, draft: Draft) -> ReviewResult:
    issues = review_claims(profile, draft.claims)
    score = alignment_score(profile, draft)
    status = ReviewStatus.CLEAN if not issues else ReviewStatus.FLAGGED
    return ReviewResult(status=status, issues=tuple(issues), score=score)


def review_claims(profile: Profile, claims: tuple[Claim, ...]) -> tuple[Issue, ...]:
    issues: list[Issue] = []
    for index, claim in enumerate(claims):
        issues.extend(_issues_for(profile, index, claim))
    return tuple(issues)


def repair_draft(profile: Profile, draft: Draft, review: ReviewResult) -> Draft:
    """Restore contradicted titles and dates. Drop credentials that are not on the profile.

    The repair never inserts a new employer, title, date, or degree.
    """

    return replace(draft, claims=repair_claims(profile, draft.claims, review.issues))


def repair_claims(
    profile: Profile,
    claims: tuple[Claim, ...],
    issues: tuple[Issue, ...],
) -> tuple[Claim, ...]:
    bad = {issue.claim_index for issue in issues}
    repaired: list[Claim] = []
    for index, claim in enumerate(claims):
        if index not in bad:
            repaired.append(claim)
            continue
        codes = {issue.code for issue in issues if issue.claim_index == index}
        if FAKE_EMPLOYER in codes or FAKE_DEGREE in codes:
            continue
        match = _experience(profile, claim.employer)
        if match is None:
            continue
        repaired.append(
            Claim(employer=match.employer, title=match.title, start=match.start, end=match.end)
        )
    return tuple(repaired)


def alignment_score(profile: Profile, draft: Draft) -> int:
    """0-100 overlap of posting keywords with profile titles. Independent of the block list."""

    haystack = f"{draft.job.role} {draft.job.description}".casefold()
    wanted = [word for word in _KEYWORDS if word in haystack]
    if not wanted:
        return 50
    titles = " ".join(item.title for item in profile.experiences).casefold()
    hits = sum(1 for word in wanted if word in titles)
    return round(100 * hits / len(wanted))


def _issues_for(profile: Profile, index: int, claim: Claim) -> list[Issue]:
    if claim.degree_school or claim.degree_name:
        if _degree_ok(profile, claim):
            return []
        return [Issue(index, FAKE_DEGREE, "degree is not on the profile")]
    if claim.employer is None:
        return []
    match = _experience(profile, claim.employer)
    if match is None:
        return [Issue(index, FAKE_EMPLOYER, "employer is not on the profile")]
    issues: list[Issue] = []
    if claim.title is not None and _norm(claim.title) != _norm(match.title):
        issues.append(Issue(index, CHANGED_TITLE, "title does not match the profile"))
    if _dates_differ(claim, match):
        issues.append(Issue(index, CHANGED_DATES, "dates do not match the profile"))
    return issues


def _degree_ok(profile: Profile, claim: Claim) -> bool:
    for degree in profile.degrees:
        school_ok = claim.degree_school is None or _norm(claim.degree_school) == _norm(
            degree.school
        )
        name_ok = claim.degree_name is None or _norm(claim.degree_name) == _norm(degree.name)
        if school_ok and name_ok:
            return True
    return False


def _experience(profile: Profile, employer: str | None) -> Experience | None:
    if employer is None:
        return None
    wanted = _norm(employer)
    for item in profile.experiences:
        if _norm(item.employer) == wanted:
            return item
    return None


def _dates_differ(claim: Claim, match: Experience) -> bool:
    if claim.start is not None and claim.start.strip() != match.start:
        return True
    if claim.end is not None and claim.end.strip() != (match.end or ""):
        return True
    return False


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()
