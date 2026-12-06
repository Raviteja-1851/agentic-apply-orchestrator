# Architecture

Designed and built by Raviteja Bejawada.

The pipeline is a scheduled orchestrator, a cheap gate, an auto-apply connector, a Notion log, a Cloudflare relay, and a reviewer that runs only when a row appears. Hiring posts from X join at the gate through a companion repository. The Python package in `orchestrator/` is a reference model of one run. `relay/` is the Worker that production uses.

## System overview

```mermaid
flowchart LR
  clock[Schedule]
  orch[Orchestrator]
  jobs[Job search API]
  radar[X Job Radar]
  jev[Jev gate]
  model[Strong model]
  apply[Auto-apply MCP]
  notion[Notion]
  relay[Cloudflare relay]
  muse[Muse]
  inbox[Inbox watcher]
  human[Human]

  clock --> orch
  jobs --> orch
  radar --> jev
  orch --> jev
  jev -->|UNSURE only| model
  model --> orch
  orch --> apply
  apply --> notion
  notion --> relay
  relay --> muse
  muse --> orch
  orch --> human
  inbox --> human
```

| Piece | Responsibility |
| --- | --- |
| Orchestrator | Six times a day: fetch, rank, start the top N, submit or hold, send the run report. |
| Job search API | Fresh postings. The orchestrator asks for 6 hours, then 24 hours, and refuses anything older than 48 hours. Staffing agencies are excluded. |
| [X Job Radar](https://github.com/Raviteja-1851/x-job-radar) | Hiring posts from X, structured into roles and passed through Jev. |
| [Jev](https://github.com/Raviteja-1851/jev-job-router) | Cheap gate. APPLY and SKIP are final. UNSURE means the text is missing, cut off, or contradictory. |
| Strong model | The orchestrator's expensive model. It reads only UNSURE postings and must return APPLY or SKIP. |
| Auto-apply MCP | Starts an application with tailoring on and submission off. Submits later, only on CLEAN. |
| Notion | One database row per started application. The row create is the event that wakes review. |
| Cloudflare relay | `relay/`. Path secret, Notion HMAC, event and database filter, then a bearer forward to Muse. |
| Muse | Scores the tailored draft against the posting. Returns CLEAN or FLAGGED. Blocks only clear fabrications. |
| Inbox watcher | Alerts on interviews, assessments, recruiter replies, and offers. |
| Human | Signatures, legal attestations, references, and anything the rules refuse to guess. |

Secrets stay in the host secret store or in Wrangler secrets. The reference runner has no secret inputs.

## One application

This is the life of a single APPLY posting, including the branches for a fabrication and for a human field. The relay forwards identifiers. Muse loads the Notion row itself, so résumé text does not pass through the Worker.

```mermaid
sequenceDiagram
  participant Clock
  participant Orch as Orchestrator
  participant Jobs as Job search API
  participant Jev as Jev
  participant Model as Strong model
  participant Apply as Auto-apply MCP
  participant Notion
  participant Relay as Cloudflare relay
  participant Muse
  participant Human

  Clock->>Orch: scheduled run
  Orch->>Jobs: fetch 6h, or 24h when the fresh window is thin
  Jobs-->>Orch: postings, agencies and rows older than 48h removed
  Orch->>Jev: rank this posting
  alt UNSURE
    Jev-->>Orch: UNSURE
    Orch->>Model: read this posting only
    Model-->>Orch: APPLY or SKIP
  else decisive
    Jev-->>Orch: APPLY or SKIP
  end
  Orch->>Apply: start top-N APPLY, tailor, do not submit
  Apply-->>Orch: draft answers and claims
  Orch->>Notion: insert the application row
  Notion->>Relay: page.created webhook
  Relay->>Relay: path secret, HMAC, event type, database
  Relay->>Muse: event id, page id, type, timestamp
  Muse->>Notion: load the draft and the posting
  Muse-->>Orch: CLEAN or FLAGGED
  alt CLEAN and no human field
    Orch->>Apply: submit
    Orch->>Human: run report, counted as applied
  else FLAGGED
    Orch->>Apply: restore titles and dates, drop unknown credentials
    Orch->>Muse: review the repaired draft once
    Muse-->>Orch: CLEAN or still FLAGGED
  else signature, attestation, or references
    Orch->>Human: hold the application
  end
```

The Worker acks Notion with `200` before the forward finishes. `ctx.waitUntil` keeps the forward alive after the response. A bad signature, a missing verification token, or the wrong path never reaches Muse. A different database or event type is acknowledged and ignored.

The Notion handshake (`verification_token`) is the exception: it is forwarded once so the subscription can be completed, and it is not written to logs.

## Review state machine

A started application waits in `PENDING_SUBMIT_REVIEW`. Muse moves it to `CLEAN` or `FLAGGED`. The orchestrator then submits, holds, or repairs. A repair returns to `PENDING_SUBMIT_REVIEW` for one more review. A second `FLAGGED` is held.

```mermaid
stateDiagram-v2
  [*] --> PENDING_SUBMIT_REVIEW: started, review before submit
  PENDING_SUBMIT_REVIEW --> CLEAN: no clear fabrication
  PENDING_SUBMIT_REVIEW --> FLAGGED: fake employer, title, date, or degree
  CLEAN --> SUBMITTED: orchestrator submits
  CLEAN --> HELD: signature, attestation, or references
  FLAGGED --> PENDING_SUBMIT_REVIEW: fabrication removed, review again
  FLAGGED --> HELD: still false after one repair
  SUBMITTED --> [*]
  HELD --> [*]
```

| State | Meaning |
| --- | --- |
| `PENDING_SUBMIT_REVIEW` | Draft exists. Muse has not accepted this version. |
| `CLEAN` | This version states only profile facts. Transient: the next step is submit or hold. |
| `FLAGGED` | At least one stated credential contradicts the profile. |
| `SUBMITTED` | Auto-apply was told to submit. Terminal for this run. |
| `HELD` | A person has to act, or the draft was still false after one repair. Terminal for this run. |

The reference runner records the path on each outcome. A truthful draft with no human field is `PENDING_SUBMIT_REVIEW → CLEAN → SUBMITTED`. A poisoned degree that the fixer drops is `PENDING_SUBMIT_REVIEW → FLAGGED → PENDING_SUBMIT_REVIEW → CLEAN → SUBMITTED`. An attestation on an otherwise clean draft is `PENDING_SUBMIT_REVIEW → CLEAN → HELD`.

## Reference model

`orchestrator/` binds the same edges as the diagram to in-memory fakes:

| Port | Production | Dry-run |
| --- | --- | --- |
| `JobSource` | Job-search API, plus X Job Radar as another source into Jev | Eight fictional postings |
| `Gate` | Jev | Keyword stand-in with the same three verdicts |
| `StrongModel` | Orchestrator model | Reads UNSURE text only |
| `Applier` | Auto-apply MCP | Builds answers from the rules and records `submit` |
| `Reviewer` | Muse | Rubric over structured claims |
| `ApplicationLog` | Notion database | In-memory row ids |
| `Notifier` | The channel that receives the run report | Captured string |
| `Credits` | Auto-apply balance | Fixed example balance |

`python -m orchestrator` always runs that dry-run. There is no live mode in this package.

## Rules the orchestrator will answer

| Question | Answer |
| --- | --- |
| Work authorization | The operator-supplied yes/no. The runner does not infer a status. |
| Salary | Posting maximum minus the configured margin. If the posting has no maximum, or the result would be negative, the question is held. |
| Start date | The run date plus the configured offset. |
| Signature, attestation, reference, or anything else | Held. No generated text. |

## What Muse blocks

The rubric compares each stated claim to a profile of real employers, titles, dates, and degrees.

| Stated value | Result |
| --- | --- |
| Employer not on the profile | `fake_employer`. The claim is dropped. |
| Same employer, different title | `changed_title`. The profile title is restored. |
| Same employer, different dates | `changed_dates`. The profile dates are restored. |
| Degree not on the profile | `fake_degree`. The claim is dropped. |
| Field left blank | Allowed. Omission is not a fabrication. |
| Case or extra spaces | Allowed. The comparison ignores them. |

A separate 0–100 alignment score measures keyword overlap with the posting. It is reported for the operator and it does not, by itself, flag a draft. Fit on the run report is the gate's rank, which decided whether the job was started.

## Inbox

The watcher is independent of the six-a-day fetch. It classifies message text and alerts only for `offer`, `assessment`, `interview`, and `recruiter_reply`. Application receipts and newsletters produce no alert. When one note names two events, the category that needs the next action wins: an offer outranks an interview, and an assessment outranks the interview it is attached to.

## Run report

Every run ends in one plain-text report:

- when it ran, and whether the fetch stayed at 6h or widened to 24h
- applied count and held count
- each submitted or held row: company, role, location, fit, and a short note
- every skip with a reason (staffing agency, older than 48h, outside the window, gate reason, strong-model reason, or below top-N)
- credits left
- illustrative cheap-gate spend (`postings × ~$0.0002`) and the strong-model escalation count
