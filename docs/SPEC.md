# Operator API

CLI actions and HTTP paths use the same workbench. HTTP POST actions accept a JSON object.

| Endpoint | Required keys | Result |
| --- | --- | --- |
| GET /healthz | None | Service status |
| GET /routes | None | Method, path and purpose for every operation |
| POST /capture | run, deliveries | Folded capture identifier and delivery counts |
| POST /inspect | capture | Folded capture or one specified block |
| POST /summary | capture, limits | Immutable descriptive observation audit |
| POST /variance-evidence | capture, max_variance | Independent per-head variance report and healthy head list |
| POST /evidence-release | id, evidence, archive | Evidence-bound restricted release descriptor |
| POST /evidence-check | evidence, archive | Evidence/archive/release version consistency report |
| POST /archive | archive, heads | Archive checksum and coverage |
| POST /release | id, archive, weights | Immutable release descriptor |
| POST /preview | from, to | Coverage changes between saved release IDs |
| POST /activate | release | Activation serial; accepts previous_serial for comparison |
| POST /active | None | Current alias or null |
| POST /accept | request, min_heads | Normalized accepted request plus its release commitment |
| POST /complete | request | Ranking receipt for the accepted request under its committed plan |
| POST /receipt | request | Result previously completed |
| POST /commitment | request | Durable release commitment bound to an accepted request |
| POST /legacy-requests | None | Pre-commitment pending requests and migration guidance |
| POST /migrate-request | request, release | Operator-attested original release for a legacy request |
| POST /events | None | Journal; accepts after and limit |

The same new evidence operations also accept alias paths `/independent-variance`,
`/variance-attribution`, `/variance` (all → `variance_evidence`),
`/certify-release`, `/variance-release` (→ `evidence_release`),
`/verify-evidence` (→ `evidence_check`) and `/acceptance` (→ `commitment`).
CLI action names use underscores, e.g.
`python3 -m rankrelay --db relay.sqlite3 action variance_evidence '{"capture":"<digest>","max_variance":4}'`.

A run has `generation`, `capture`, `protocol` and its list of distinct `heads`. Optional `width` limits the distinct blocks accepted. An observation has `capture`, `block`, `head`, `revision` and `value`. It may set `verdict` to valid, withdrawn or rejected. Withdrawn and rejected rows have a null value. Scores may be JSON numbers or decimal strings within the input range.

A candidate archive has `generation`, `serial` and `items`. Every item has a `key` and `scores` by head and can set a `group` or a `hold`. An archive can contain incomplete candidates. A candidate missing any active head score is ineligible for that release. A request optionally includes `top`, `group` and `omit`. Missing coverage is reported in the receipt. If the release supplies fewer than the minimum requested heads the receipt reports unavailable and contains no ranking.

A completed result includes the realized release, archive, weights' participating heads, ranked items and a content receipt. Rank ties are ordered by candidate key. The result retains its original receipt after later activations. Counts reported by capture include this delivery attempt; the capture identifier represents effective accepted and excluded observations.

## Independent variance evidence (`/variance-evidence`)

The descriptive `/summary` audit reports each head's raw score widening, which includes the shared, unobserved block difficulty. The variance evidence action instead attributes **independent** head fluctuation inside one `(generation, protocol, capture)` scope:

- It reads the folded capture and uses only blocks where all three declared heads have a valid latest observation (`complete: true`). Revisions, re-sent identical objects, withdrawals and conflicts are already folded by the capture rules; shuffled or segmented deliveries yield the same capture and report identity.
- At least **8 aligned complete blocks** are required (`min_blocks` defaults to 8 and cannot be lowered). Different generations, protocols, missing heads or same-named/different-block records are never merged to fill the count.
- Model: `y[b,h] = mu + block_difficulty[b] + head_level[h] + eps[b,h]`, with mutually uncorrelated per-head disturbances and population variances `theta[h]` over the participating blocks. Pairwise within-block differences cancel the block term exactly; for three heads the three population difference variances `V[h,j] = theta[h] + theta[j]` invert exactly to the three `theta` values using rational arithmetic. Any common translation per block (including very large integer offsets) leaves every variance unchanged.
- The operator cap is `max_variance` (a nonnegative number or decimal string; `limits.allowed_variance` and `limit` are accepted aliases). A head with `variance <= cap` passes, so equality passes.
- The report contains `identity` (evidence kind/estimator, capture digest and id, generation, protocol, aligned block count and ids, basis, cap), per-head exact `variances` (rendered as decimal or `numerator/denominator` strings), `pairwise_variances`, `verdict` (`compatible`, `incompatible`, `insufficient-blocks`, `unsupported-head-count`), `evidence_valid`, `releasable`, `healthy_heads` (also `eligible_heads`/`available_heads`), `blocked_heads` and machine-readable `reasons`, plus a content `digest`. Reports are persisted in the `variance_evidence` namespace keyed by digest.
- If the block count is insufficient the verdict is `insufficient-blocks`. If the inversion yields a strictly negative variance the verdict is `incompatible`; the negative value is reported, never clamped to zero, and the report is not releasable. Either case returns the report with HTTP 200 (the reason is in the body) and `/evidence-release` refuses to bind it (HTTP 400).

`/evidence-release` takes `id`, `evidence` (report digest), `archive` (archive digest) and optional `weights` (default equal weights over the healthy heads; `heads` as a list is also accepted). It verifies the report checksum, that the report generation equals the archive generation, that the report is compatible/releasable and that the release's actual weight head set is exactly the healthy set. The saved release carries an `evidence_binding` (evidence digest, capture identity, generation, block count, cap, per-head variances, healthy heads, archive and weights) and an embedded `consistency` block; its digest covers the binding. `/evidence-check` re-runs these links for an evidence/archive and optionally a saved release.

For the supplied same-case eight-block fixtures with cap `4`: `trial("stable")` yields variances `audio=1, blend=1, visual=1` and all three heads healthy; `trial("canary")` yields `audio=1, blend=25, visual=1`, so only `audio` and `visual` are healthy and the public block-difficulty spread is not attributed to them.

## Acceptance commitments and delivery

`/accept` now persists a **commitment envelope** in the `requests` record: the normalized query plus the exact active release id, release digest, archive digest/serial, generation, participating heads, weights, evidence digest (when bound) and alias serial at acceptance. Completion ranks the stored query against that committed immutable release and archive — never against the current alias pointer. A later legal activation, rollback or process restart therefore cannot change an accepted-but-uncompleted request's ranking or its explicit unavailable state.

- Re-posting the same request id with the same normalized payload returns the original commitment (`replayed: true`; if a receipt exists it is returned as `result`). Same id with a different payload is rejected with HTTP 409 `conflict`.
- `/complete` first returns an existing receipt (old completed receipts stay readable), then resolves the commitment. New queries accepted after an activation use the new plan.
- Only one alias scope exists; `/activate` advances its serial by exactly one and atomically replaces the pointer, so two plans are never active simultaneously.
- Requests stored by older versions as bare query documents without a commitment cannot be attributed to a historical release from the current pointer. `/complete` (and a same-payload `/accept` replay) raises HTTP 409 with code `historical-commitment-missing` and a migration explanation. `/legacy-requests` lists them (with `pending-legacy`/`completed` state); `/migrate-request` `{"request": id, "release": "<operator-attested release id>"}` explicitly binds the attested original release in a journaled rewrite, after which `/complete` computes the real ranking. Completed legacy receipts need no migration and remain readable via `/receipt` and `/complete`.

HTTP status 404 means the route or record cannot be found. A reused identifier with a conflicting immutable body yields 409. Invalid inputs yield 400. CLI errors return a nonzero status and JSON; coded errors additionally include `code` and `details`.

## Read-only investigation tools

The following paths also have CLI actions with underscores in place of hyphens.
`/observed-change` compares two accepted capture identifiers and reports revised,
gained or missing observations. `/candidate-change` compares candidate archives
for score, group and hold changes. Both use `from` and `to` keys.

`/inspect-extremes` accepts `capture`, `limits` and a positive `multiplier`;
it reports descriptive extreme observations without modifying a capture.
`/switch-impact` takes two release IDs via `from` and `to`, a `groups` list
and `min_heads`. It compares which groups would actually have candidates with
that coverage. It does not advance the alias.

`/receipt-change` compares rank and head score differences between two actual
completed requests, identified by `from` and `to`. `/inventory` exposes the
journal's stable counts and live alias. `/records` takes `namespace` and optional
`limit` and `cursor`; cursors are exclusive.
