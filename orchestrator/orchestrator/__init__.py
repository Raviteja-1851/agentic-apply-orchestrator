"""Reference model of the agentic apply orchestrator.

The production agents run on their own schedules and connectors. This package
is the control flow: fetch, gate, start, review, submit or hold, and report.
It ships with in-memory example postings and does not read secrets or open
network connections.
"""

__version__ = "0.1.0"
