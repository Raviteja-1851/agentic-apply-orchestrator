# Design decisions

Designed and built by Raviteja Bejawada.

These are the choices that keep the pipeline cheap, honest, and operable. The reference code in `orchestrator/` and the Worker in `relay/` follow them.

## Cost tiering: cheap gate, then a strong model

Most postings in a fetch are obvious skips or obvious matches. Paying a large model to read all of them dominates the cost of a six-times-a-day loop.

Jev is the first reader. It is a small model call with three verdicts:

- **APPLY** and **SKIP** are final. The orchestrator does not reopen them.
- **UNSURE** is reserved for a posting whose text is missing, cut off, or in conflict with itself. That is the only row sent to the orchestrator's strong model.

The illustrative unit cost of the gate is about **$0.0002 per posting**. A run that ranks a few dozen roles spends cents on the gate and pays the strong-model rate only for the handful of UNSURE rows. The run report prints `postings × ~$0.0002` and the escalation count, so a run that starts sending everything upward is visible the same day.

The reference gate is a keyword stand-in with the same contract, so the tests can prove the wiring: APPLY and SKIP never call `StrongModel.resolve`, and a second UNSURE from that model becomes a skip rather than a loop. The production gate is [Jev](https://github.com/Raviteja-1851/jev-job-router). [X Job Radar](https://github.com/Raviteja-1851/x-job-radar) feeds extra hiring posts into that same gate instead of into the strong model.

Top-N is applied after ranking. A good posting below the cut is reported as `below top-N for this run` and is not started, so tailoring and review are not spent on roles the run will not submit.

## Event-driven review

The orchestrator writes a Notion row when it starts an application, then leaves. Notion delivers `page.created` (and later property updates) to the Cloudflare Worker. The Worker checks the path secret and the HMAC, filters to the applications database, and wakes Muse with the event id and page id. Muse loads the row and returns CLEAN or FLAGGED.

That split matters for two reasons.

Review happens when the draft exists, not at the next of the six scheduled fetches. A four-hour gap is acceptable for discovering new postings. It is a poor way to notice that a draft is ready to check.

The scheduled run stays a batch job: fetch, rank, start, report. It does not sit in a poll loop against Notion or the auto-apply service waiting for review. The reference package calls the rubric in-process so the state machine can be tested without Notion; production review is the webhook path in `relay/`.

The Worker answers Notion with `200` and finishes the forward inside `ctx.waitUntil`. Notion needs that fast acknowledgement. Events for another database, or types outside `page.created` and `page.properties_updated`, are acknowledged and dropped. Until `NOTION_VERIFICATION_TOKEN` is configured, ordinary events fail closed. Logs are structured JSON and omit the request path, the body, and the handshake token, because the path is `RELAY_PATH_SECRET` and the handshake token is a credential.

## Human-in-the-loop boundaries

The orchestrator answers three kinds of question from configuration and from the posting. Everything else waits.

| Kind | Who answers | Why |
| --- | --- | --- |
| Work authorization | Rules, from an operator-supplied yes or no | A boolean the operator set. The model is not asked to infer a status. |
| Salary | Rules: posting maximum minus a configured margin | The number is derived from the posting. If the posting states no maximum, or the margin would push the answer below zero, the question is held rather than invented. |
| Start date | Rules: run date plus a configured offset | A calendar fact, not a judgment. |
| Signature, legal attestation, references | Human | These are statements a person has to stand behind. |
| Any other question | Human | An unknown prompt is not a license to improvise. |

A CLEAN review does not override this. An application that needs an attestation is held even when every credential on the draft is true. The auto-apply call to submit is not made. The Notion row still exists, because the application was started and a person needs the link.

One repair of a FLAGGED draft is automatic, because that repair only deletes or restores profile facts. If the second review is still FLAGGED, the application is held. The runner does not keep editing.

## No-fabrication policy

Tailoring may select and phrase records that are already on the profile. It may leave a role off. It may not introduce an employer, change a title, change dates, or add a degree.

Muse's block list is that short on purpose. A broad "does this sound strong enough?" check would punish honest drafts and invite the model to embellish until the score moved. Fit was already decided by the gate, before any tailoring. The reviewer's job is to stop a clear lie from being submitted.

The reference rubric makes the same distinction testable:

- A stated employer, title, date, or degree that disagrees with the profile is FLAGGED.
- A blank field is silence, not a fabrication.
- Case and spacing differences are not a different employer.
- The alignment score can be zero on a truthful draft, and the status stays CLEAN.

The fixer is not allowed to invent a replacement credential. A wrong title or date on a real employer is restored from the profile. An unknown employer or degree is dropped. The repaired draft is reviewed again, once.

The dry-run injects a single fictional degree into one example draft so this path is visible in the report (`flagged: fake_degree`, then `fabrication removed before submit`). That claim is a fixture. It is not part of the example profile.

## Observability via run reports

The operator-facing record of a run is one report, not a dashboard query.

It includes the fetch window that was actually used, the applied count, the held count, credits left, and a line per started application: company, role, location, fit, and why it was submitted or held. Every posting that was fetched and not started is a skip with a reason, including agencies, stale rows, gate decisions, strong-model decisions, and the top-N cut. The cheap-gate line and the strong-model escalation count show whether the cost boundary held.

Worker logs cover the other half: handshake received, forward failed, bearer secret missing. They are JSON so they can be filtered, and they are sampled with Workers traces enabled in `wrangler.toml`. They do not duplicate the report and they do not contain the draft.

Together, a run can be checked from the report alone: how many were submitted, which companies, why the others were skipped, whether a draft was repaired or held, and whether the strong model was used as a fallback or as the default path.
