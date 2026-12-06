from datetime import timedelta

import pytest

from orchestrator.rules import Policy, answer_form
from tests.helpers import NOW, make_job, questions


def _policy(**overrides: object) -> Policy:
    base = {"work_authorized": True, "salary_margin": 5, "start_offset_days": 14}
    base.update(overrides)
    return Policy(**base)  # type: ignore[arg-type]


def test_salary_is_posting_max_minus_the_margin():
    job = make_job(salary_max=100, questions=questions("salary"))
    result = answer_form(job, _policy(), NOW)
    assert result.answer_map == {"salary": "95"}
    assert result.needs_human is False


def test_missing_posting_maximum_is_held_instead_of_invented():
    job = make_job(salary_max=None, questions=questions("salary"))
    result = answer_form(job, _policy(), NOW)
    assert result.answers == ()
    assert result.human_fields == ("salary",)


def test_negative_result_is_held():
    job = make_job(salary_max=3, questions=questions("salary"))
    result = answer_form(job, _policy(salary_margin=5), NOW)
    assert "salary" not in result.answer_map
    assert result.human_fields == ("salary",)


def test_work_authorization_uses_the_configured_fact_only():
    job = make_job(questions=questions("work_authorization"))
    yes = answer_form(job, _policy(work_authorized=True), NOW)
    no = answer_form(job, _policy(work_authorized=False), NOW)
    assert yes.answer_map["work_authorization"] == "Yes"
    assert no.answer_map["work_authorization"] == "No"


def test_start_date_is_the_configured_offset():
    job = make_job(questions=questions("start_date"))
    result = answer_form(job, _policy(start_offset_days=14), NOW)
    expected = (NOW + timedelta(days=14)).date().isoformat()
    assert result.answer_map["start_date"] == expected
    assert expected == "2026-12-20"


def test_legal_and_unknown_questions_are_held_without_an_answer():
    job = make_job(questions=questions("attestation", "signature", "reference", "portfolio_url"))
    result = answer_form(job, _policy(), NOW)
    assert result.answers == ()
    assert result.human_fields == ("attestation", "signature", "reference", "portfolio_url")


def test_duplicate_human_kinds_are_reported_once():
    job = make_job(questions=questions("attestation", "attestation"))
    result = answer_form(job, _policy(), NOW)
    assert result.human_fields == ("attestation",)


def test_margin_cannot_be_negative():
    with pytest.raises(ValueError, match="salary_margin"):
        Policy(work_authorized=True, salary_margin=-1)
