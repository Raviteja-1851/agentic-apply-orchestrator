"""Print one dry-run report. This entrypoint never calls a network or reads a secret."""

from __future__ import annotations

import argparse

from orchestrator.examples import build_example
from orchestrator.models import RunResult


def run_example() -> RunResult:
    return build_example().orchestrator.run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="orchestrator",
        description="Run the reference orchestrator on fictional postings.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use fictional postings and skip every network call. This is the only mode.",
    )
    parser.parse_args(argv)
    result = run_example()
    print(result.report, end="")
    return 0
