# Second-reader review record

Status: **pending**. No expected outcome in this pack has been independently reviewed
yet, and no commitment has been posted.

## What the reviewer checks

For every case in `cases.py`:

1. The cited section supports the expected decision, status, and error code at the
   recorded strength (`must`, `should`, `configured_policy`, `event_rule`,
   `pack_policy`, `unspecified`).
2. The case is single-factor: exactly one element of an otherwise valid request is
   changed.
3. Behaviour the specifications leave open is `unspecified`, never `must`.
4. The public row describes setup and stimulus only, without expected outcomes.

## Record

| Field | Value |
|---|---|
| Reviewer | — |
| Date | — |
| Pack version | 0.1.0 |
| Profiles reviewed | `london-2027-03+id-jag-05`, `london-2027-03+id-jag-06` |
| Findings and changes | — |
| Commitment (SHA-256 of `evaluator/manifest.json`) | — |
| Commitment posted to openid-aiim | — |
