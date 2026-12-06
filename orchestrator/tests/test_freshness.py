from datetime import timedelta

import pytest

from orchestrator.adapters import MemorySource
from orchestrator.freshness import MAX_AGE, classify, collect, rejection_reason
from tests.helpers import NOW, make_job


def test_six_hour_window_is_enough_when_it_fills_the_run():
    fresh = make_job(id="fresh")
    source = MemorySource({"6h": [fresh], "24h": [make_job(id="day")]})
    result = collect(source, NOW, min_results=1)
    assert result.window == "6h"
    assert source.calls == ["6h"]
    assert [job.id for job in result.accepted] == ["fresh"]


def test_thin_window_widens_to_twenty_four_hours_and_replaces_the_narrow_set():
    source = MemorySource(
        {
            "6h": [make_job(id="only-fresh")],
            "24h": [
                make_job(id="only-fresh"),
                make_job(id="later", posted_at=NOW - timedelta(hours=20)),
            ],
        }
    )
    result = collect(source, NOW, min_results=2)
    assert result.fetched_windows == ("6h", "24h")
    assert result.window == "24h"
    assert [job.id for job in result.accepted] == ["only-fresh", "later"]


def test_staffing_agency_is_rejected_before_ranking():
    agency = make_job(id="agency", company="Fabrikam Staffing", company_type="staffing_agency")
    accepted, rejected = classify([agency], NOW, window=timedelta(hours=6))
    assert accepted == []
    assert rejected[0].reason == "staffing agency"


def test_unknown_company_type_fails_closed():
    mystery = make_job(company_type="unknown")
    assert rejection_reason(mystery, NOW, window=timedelta(hours=6)) == "unknown company type"


def test_forty_eight_hour_cap_beats_a_wider_window():
    edge = make_job(id="edge", posted_at=NOW - MAX_AGE)
    past = make_job(id="past", posted_at=NOW - MAX_AGE - timedelta(seconds=1))
    accepted, rejected = classify([past, edge], NOW, window=timedelta(hours=72))
    assert [job.id for job in accepted] == ["edge"]
    assert rejected[0].reason == "older than 48h"


def test_item_outside_the_requested_window_is_dropped_even_under_the_cap():
    stale = make_job(posted_at=NOW - timedelta(hours=10))
    reason = rejection_reason(stale, NOW, window=timedelta(hours=6))
    assert reason == "outside fetch window"


def test_future_timestamp_is_rejected():
    future = make_job(posted_at=NOW + timedelta(minutes=5))
    assert rejection_reason(future, NOW, window=timedelta(hours=6)) == "posted_at is in the future"


def test_naive_timestamps_are_refused():
    naive = make_job(posted_at=NOW.replace(tzinfo=None))
    with pytest.raises(ValueError, match="timezone-aware"):
        rejection_reason(naive, NOW, window=timedelta(hours=6))


def test_min_results_must_be_positive():
    source = MemorySource({"6h": [], "24h": []})
    with pytest.raises(ValueError, match="min_results"):
        collect(source, NOW, min_results=0)
