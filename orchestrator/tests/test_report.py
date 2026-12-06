from datetime import UTC, datetime

from orchestrator.models import Outcome, ReviewState, RunResult, Skip
from orchestrator.report import format_report, gate_cost_line

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def _outcome(company: str, state: ReviewState, notes: tuple[str, ...] = ()) -> Outcome:
    return Outcome(
        company=company,
        role="AI Engineer",
        location="Remote, US",
        fit=90,
        state=state,
        path=(state,),
        notes=notes,
        row_id=f"row-{company}",
    )


def _result(**overrides: object) -> RunResult:
    base: dict[str, object] = {
        "generated_at": NOW,
        "window": "6h",
        "submitted": (),
        "held": (),
        "skipped": (),
        "credits_left": 40,
        "gate_calls": 2,
        "strong_model_calls": 1,
        "report": "",
    }
    base.update(overrides)
    return RunResult(**base)  # type: ignore[arg-type]


def test_gate_cost_uses_the_illustrative_unit_price():
    assert gate_cost_line(0) == "Cheap gate: 0 postings x ~$0.0002 illustrative = ~$0.0000"
    assert gate_cost_line(2) == "Cheap gate: 2 postings x ~$0.0002 illustrative = ~$0.0004"
    assert gate_cost_line(6) == "Cheap gate: 6 postings x ~$0.0002 illustrative = ~$0.0012"


def test_report_lists_applied_rows_holds_skips_and_credits():
    report = format_report(
        _result(
            submitted=(
                _outcome(
                    "Contoso Systems",
                    ReviewState.SUBMITTED,
                    ("fabrication removed before submit",),
                ),
            ),
            held=(_outcome("Adventure Works", ReviewState.HELD, ("needs human: attestation",)),),
            skipped=(Skip("Fabrikam Staffing", "AI Engineer", "Remote, US", "staffing agency"),),
        )
    )
    assert "Run report — 2026-12-06 12:00 UTC" in report
    assert "Fetch window: 6h" in report
    assert "Applied: 1" in report
    assert "Held: 1" in report
    assert "Credits left: 40" in report
    assert "Contoso Systems | AI Engineer | Remote, US | fit 90" in report
    assert "fabrication removed before submit" in report
    held_line = "Adventure Works | AI Engineer | Remote, US | fit 90 | needs human: attestation"
    assert held_line in report
    assert "Fabrikam Staffing | AI Engineer | Remote, US | staffing agency" in report
    assert "Strong-model escalations: 1" in report


def test_empty_sections_are_explicit():
    report = format_report(_result())
    assert report.count("- (none)") == 3
