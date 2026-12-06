"""Plain-text run report. Illustrative gate cost only; this is not an invoice."""

from __future__ import annotations

from decimal import Decimal

from orchestrator.models import Outcome, RunResult, Skip

# Portfolio figure for the cheap gate. The reference runner multiplies it by
# the number of postings actually ranked. It is not a measured bill.
GATE_UNIT_COST = Decimal("0.0002")


def format_report(result: RunResult) -> str:
    when = result.generated_at.strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"Run report — {when}",
        f"Fetch window: {result.window}",
        f"Applied: {len(result.submitted)}",
        f"Held: {len(result.held)}",
        f"Credits left: {result.credits_left}",
        "",
        "Submitted",
        *_rows(result.submitted),
        "",
        "Held",
        *_rows(result.held),
        "",
        "Skipped",
        *_skips(result.skipped),
        "",
        gate_cost_line(result.gate_calls),
        f"Strong-model escalations: {result.strong_model_calls}",
    ]
    return "\n".join(lines) + "\n"


def gate_cost_line(calls: int) -> str:
    total = (GATE_UNIT_COST * calls).quantize(Decimal("0.0001"))
    return f"Cheap gate: {calls} postings x ~${GATE_UNIT_COST} illustrative = ~${total}"


def _rows(outcomes: tuple[Outcome, ...]) -> list[str]:
    if not outcomes:
        return ["- (none)"]
    rendered = []
    for outcome in outcomes:
        line = f"- {outcome.company} | {outcome.role} | {outcome.location} | fit {outcome.fit}"
        if outcome.notes:
            line = f"{line} | {' | '.join(outcome.notes)}"
        rendered.append(line)
    return rendered


def _skips(skips: tuple[Skip, ...]) -> list[str]:
    if not skips:
        return ["- (none)"]
    return [f"- {skip.company} | {skip.role} | {skip.location} | {skip.reason}" for skip in skips]
