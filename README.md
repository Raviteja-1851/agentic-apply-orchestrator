# Agentic Apply Orchestrator

Designed and built by Raviteja Bejawada.

A scheduled multi-agent pipeline that finds fresh roles, spends almost nothing deciding which ones to skip, and only then tailors an application. A separate reviewer checks the draft before anything is submitted. People stay in the loop for signatures, legal attestations, and references.

This repository is the public design of that system, the Cloudflare Worker that wakes the reviewer, and a small Python reference model you can run offline.

## System

```mermaid
flowchart TD
  clock[Scheduled run, six times a day]
  fetch[Fetch postings: 6h, then 24h, drop anything older than 48h]
  gate[Jev gate: APPLY, SKIP, or UNSURE]
  model[Strong model reads UNSURE only]
  topn[Start the top N APPLY jobs]
  notion[Write one Notion row per started application]
  relay[Notion webhook through the Cloudflare relay]
  muse[Muse scores the tailored draft]
  submit[Submit a CLEAN draft]
  repair[Remove a fabrication and review again]
  hold[Hold a signature, attestation, or reference]
  report[Run report]

  clock --> fetch --> gate
  gate -->|APPLY| topn
  gate -->|SKIP| report
  gate -->|UNSURE| model
  model -->|APPLY| topn
  model -->|SKIP| report
  topn --> notion --> relay --> muse
  muse -->|CLEAN, no human field| submit --> report
  muse -->|FLAGGED| repair --> muse
  muse -->|CLEAN, human field| hold --> report
```

Six runs a day leave about four hours between them. The first fetch window is six hours, so a role that appears just after a run is still inside the next run. If that window is too thin, the orchestrator asks for twenty-four hours. Nothing older than forty-eight hours is ranked.

## Highlights

- **Cheap gate, then a strong model.** [Jev](https://github.com/Raviteja-1851/jev-job-router) returns APPLY, SKIP, or UNSURE. APPLY and SKIP are final. Only UNSURE is handed to the expensive orchestrator model. Illustrative gate cost is about **$0.0002 per posting**.
- **Review before submit.** Top-N APPLY jobs are started through the auto-apply service's MCP connector with résumé tailoring on and submission off. Muse must return CLEAN before the orchestrator submits.
- **Fabrications are the only automatic block.** Fake employers, changed titles, changed dates, and fake degrees are flagged. Rewording real experience is allowed. The orchestrator repairs a flagged draft once, then holds it if it is still false.
- **A person answers the legal parts.** Work authorization, salary, and start date come from rules. Signatures, attestations, and references are held.
- **One report per run.** Applied count, each company / role / location / fit, every skip with a reason, credits left, gate spend, and how many postings reached the strong model.
- **The inbox stays quiet** unless a message is an interview, an assessment, a recruiter reply, or an offer.

## Companion repositories

| Repository | Role |
| --- | --- |
| [jev-job-router](https://github.com/Raviteja-1851/jev-job-router) | Jev. Cheap LLM gate and ranker. APPLY and SKIP are decisive; UNSURE is the only row the orchestrator model reads. |
| [x-job-radar](https://github.com/Raviteja-1851/x-job-radar) | Hiring posts from X, turned into structured roles and sent through the same Jev gate. |

## Layout

| Path | What it is |
| --- | --- |
| `relay/` | Cloudflare Worker. Checks the Notion webhook and wakes Muse. |
| `orchestrator/` | Reference Python model of one run, with a dry-run and pytest suite. |
| `docs/architecture.md` | System diagram, one application from fetch to submit, and the review state machine. |
| `docs/design-decisions.md` | Cost tiering, event-driven review, human boundaries, the no-fabrication rule, and run reports. |
| `.github/workflows/ci.yml` | Ruff, pytest, and the Worker tests. |

The Python package is a runnable model of the control flow. Production Jev, Muse, and the orchestrator are separate agents. The Worker in `relay/` is the real webhook path.

## Dry-run quickstart

The dry-run uses fictional companies and never opens a network connection or reads a secret.

```bash
cd orchestrator
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m orchestrator
```

`python -m orchestrator --dry-run` is the same run. The printed report lists what would be submitted, what would be held, and why the rest were skipped.

```bash
ruff check .
pytest
```

Worker tests use Node's built-in test runner and have no npm dependencies:

```bash
cd relay
npm test
```

## Relay

Notion posts to `https://<worker>/n/<RELAY_PATH_SECRET>`. The Worker checks that path, verifies `X-Notion-Signature` with `NOTION_VERIFICATION_TOKEN`, keeps `page.created` and `page.properties_updated` for the configured database, and forwards a short event to Muse with `ROUTINE_WEBHOOK_SECRET`. It answers Notion immediately and finishes the forward with `waitUntil`.

`relay/wrangler.toml` holds placeholders only. Secrets are set with `wrangler secret put`, not committed:

- `RELAY_PATH_SECRET`
- `NOTION_VERIFICATION_TOKEN`
- `ROUTINE_WEBHOOK_SECRET`

Until the verification token is set, signed events fail closed. The one-time Notion handshake is forwarded so the subscription can be finished, and the token is not written to Worker logs. The request path is not logged either, because the path is the shared secret.

## Tech stack

- **Python 3.11+** for the reference orchestrator
- **Cloudflare Workers** for the Notion relay
- **Notion API** for the application row and the webhook that wakes review
- **MCP** for the auto-apply connector
- **LLM APIs** for the cheap gate and the strong model that sees UNSURE only

## Further reading

- [Architecture](docs/architecture.md)
- [Design decisions](docs/design-decisions.md)

## Public-repo boundaries

Placeholders stand in for webhook URLs, Notion ids, and secrets. The dry-run postings, employers, and degrees are fictional. This tree does not contain contact details, work-authorization documents, résumé prose, or real application records.

## License

[MIT](LICENSE). Copyright (c) 2026 Raviteja Bejawada.
