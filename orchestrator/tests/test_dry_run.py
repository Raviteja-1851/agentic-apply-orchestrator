from orchestrator.dry_run import main, run_example
from orchestrator.examples import EXAMPLE_JOBS, build_example
from orchestrator.models import GateDecision, Verdict


def test_dry_run_report_covers_submit_hold_and_skips(capsys):
    assert main([]) == 0
    report = capsys.readouterr().out
    assert report.startswith("Run report — 2026-12-06 12:00 UTC\n")
    for line in (
        "Fetch window: 6h",
        "Applied: 2",
        "Held: 1",
        "Credits left: 40",
        "Contoso Systems | Agentic AI Engineer | Remote, US | fit 91",
        "flagged: fake_degree",
        "fabrication removed before submit",
        "Northwind Labs | AI Engineer | Austin, TX | fit 88",
        "Adventure Works | Machine Learning Engineer | Chicago, IL | fit 84",
        "needs human: attestation",
        "Fabrikam Staffing | AI Engineer | Remote, US | staffing agency",
        "Old Posting Co | AI Engineer | Remote, US | older than 48h",
        (
            "Thin Description Co | AI Engineer | Remote, US | "
            "no concrete overlap after the strong-model read"
        ),
        "Graphic Studio | Graphic Designer | Seattle, WA | role outside target",
        "Litware | AI Engineer | Remote, US | below top-N for this run",
        "Cheap gate: 6 postings x ~$0.0002 illustrative = ~$0.0012",
        "Strong-model escalations: 1",
    ):
        assert line in report
    assert "@" not in report
    assert "Fictional Institute" not in report


def test_dry_run_flag_accepts_the_explicit_switch(capsys):
    assert main(["--dry-run"]) == 0
    assert "Applied: 2" in capsys.readouterr().out


def test_example_run_calls_the_expensive_model_once():
    bundle = build_example()
    result = bundle.orchestrator.run()
    assert bundle.source.calls == ["6h"]
    assert bundle.strong.seen == ["job-thin"]
    assert "job-fabrikam" not in bundle.gate.seen
    assert "job-old" not in bundle.gate.seen
    assert bundle.applier.submitted == ["job-contoso", "job-northwind"]
    assert [row[0] for row in bundle.log.rows] == [
        "row-job-contoso",
        "row-job-northwind",
        "row-job-adventure",
    ]
    assert result.strong_model_calls == 1
    assert run_example().gate_calls == 6


def test_example_answers_follow_policy_and_only_one_draft_is_poisoned():
    bundle = build_example()
    northwind = next(job for job in EXAMPLE_JOBS if job.id == "job-northwind")
    decision = GateDecision(northwind, Verdict.APPLY, 88, "matches")
    draft = bundle.applier.prepare(northwind, decision)
    assert draft.answer_map == {"auth": "Yes", "pay": "95", "start": "2026-12-20"}
    assert draft.needs_human is False
    contoso = next(job for job in EXAMPLE_JOBS if job.id == "job-contoso")
    poisoned = bundle.applier.prepare(contoso, GateDecision(contoso, Verdict.APPLY, 91, "matches"))
    assert any(claim.degree_school == "Fictional Institute" for claim in poisoned.claims)


def test_ranked_example_postings_meet_the_gate_length_rule():
    long_enough = {
        "job-contoso",
        "job-northwind",
        "job-adventure",
        "job-litware",
        "job-fabrikam",
        "job-old",
        "job-graphic",
    }
    for job in EXAMPLE_JOBS:
        if job.id in long_enough:
            assert len(job.description) >= 80
        if job.id == "job-thin":
            assert len(job.description) < 80
