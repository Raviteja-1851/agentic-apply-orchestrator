from orchestrator.models import Claim, Degree, Experience, Profile, ReviewStatus
from orchestrator.rubric import (
    alignment_score,
    repair_claims,
    repair_draft,
    review_claims,
    review_draft,
    truthful_claims,
)
from tests.helpers import make_draft, make_job

PROFILE = Profile(
    experiences=(
        Experience("Example Analytics", "Machine Learning Engineer", "2022-01", "2024-06"),
        Experience("Example Robotics", "AI Engineer", "2024-07", None),
    ),
    degrees=(Degree("Example State University", "B.S. Computer Science"),),
)


def _codes(claims: tuple[Claim, ...]) -> list[str]:
    return [issue.code for issue in review_claims(PROFILE, claims)]


def test_profile_claims_are_clean():
    result = review_draft(PROFILE, make_draft(claims=truthful_claims(PROFILE)))
    assert result.status is ReviewStatus.CLEAN
    assert result.issues == ()


def test_case_and_spacing_do_not_count_as_a_different_employer():
    claim = Claim(employer="  example   robotics ", title="ai engineer", start="2024-07", end=None)
    assert _codes((claim,)) == []


def test_unknown_employer_is_a_fake_employer():
    claim = Claim(employer="Fictional Institute", title="AI Engineer", start="2024-07")
    assert _codes((claim,)) == ["fake_employer"]


def test_changed_title_and_dates_are_flagged_and_then_restored():
    claim = Claim(
        employer="Example Robotics",
        title="Staff Engineer",
        start="2020-01",
        end="2021-01",
    )
    issues = review_claims(PROFILE, (claim,))
    assert [issue.code for issue in issues] == ["changed_title", "changed_dates"]
    repaired = repair_claims(PROFILE, (claim,), issues)
    assert repaired == (
        Claim(employer="Example Robotics", title="AI Engineer", start="2024-07", end=None),
    )
    assert review_claims(PROFILE, repaired) == ()


def test_unknown_degree_is_dropped_rather_than_replaced():
    fake = Claim(degree_school="Fictional Institute", degree_name="Ph.D. Machine Learning")
    real = truthful_claims(PROFILE)
    issues = review_claims(PROFILE, real + (fake,))
    assert issues[-1].code == "fake_degree"
    repaired = repair_claims(PROFILE, real + (fake,), issues)
    assert repaired == real


def test_omitting_a_date_is_not_a_fabrication():
    claim = Claim(employer="Example Analytics", title="Machine Learning Engineer")
    assert _codes((claim,)) == []


def test_a_low_alignment_score_does_not_flag_a_truthful_draft():
    job = make_job(
        role="Platform Engineer",
        description="Python services and internal libraries for the data platform team.",
    )
    draft = make_draft(job, claims=truthful_claims(PROFILE))
    result = review_draft(PROFILE, draft)
    assert alignment_score(PROFILE, draft) == 0
    assert result.score == 0
    assert result.status is ReviewStatus.CLEAN


def test_repair_draft_leaves_human_fields_untouched():
    fake = Claim(degree_school="Fictional Institute", degree_name="Ph.D. Machine Learning")
    draft = make_draft(claims=(fake,), needs_human=True, human_fields=("attestation",))
    review = review_draft(PROFILE, draft)
    repaired = repair_draft(PROFILE, draft, review)
    assert repaired.claims == ()
    assert repaired.needs_human is True
    assert repaired.human_fields == ("attestation",)
