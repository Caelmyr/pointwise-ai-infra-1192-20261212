# Operator API

CLI actions and HTTP paths use the same workbench. HTTP POST actions accept a JSON object.

| Endpoint | Required keys | Result |
| --- | --- | --- |
| GET /healthz | None | Service status |
| GET /routes | None | Method, path and purpose for every operation |
| POST /capture | run, deliveries | Folded capture identifier and delivery counts |
| POST /inspect | capture | Folded capture or one specified block |
| POST /summary | capture, limits | Immutable descriptive observation audit |
| POST /archive | archive, heads | Archive checksum and coverage |
| POST /release | id, archive, weights | Immutable release descriptor |
| POST /preview | from, to | Coverage changes between saved release IDs |
| POST /activate | release | Activation serial; accepts previous_serial for comparison |
| POST /active | None | Current alias or null |
| POST /accept | request, min_heads | Normalized accepted request |
| POST /complete | request | Ranking receipt for the accepted request |
| POST /receipt | request | Result previously completed |
| POST /events | None | Journal; accepts after and limit |

A run has `generation`, `capture`, `protocol` and its list of distinct `heads`. Optional `width` limits the distinct blocks accepted. An observation has `capture`, `block`, `head`, `revision` and `value`. It may set `verdict` to valid, withdrawn or rejected. Withdrawn and rejected rows have a null value. Scores may be JSON numbers or decimal strings within the input range.

A candidate archive has `generation`, `serial` and `items`. Every item has a `key` and `scores` by head and can set a `group` or a `hold`. An archive can contain incomplete candidates. A candidate missing any active head score is ineligible for that release. A request optionally includes `top`, `group` and `omit`. Missing coverage is reported in the receipt. If the release supplies fewer than the minimum requested heads the receipt reports unavailable and contains no ranking.

A completed result includes the realized release, archive, weights' participating heads, ranked items and a content receipt. Rank ties are ordered by candidate key. The result retains its original receipt after later activations. Counts reported by capture include this delivery attempt; the capture identifier represents effective accepted and excluded observations.

HTTP status 404 means the route or record cannot be found. A reused identifier with a conflicting immutable body yields 409. Invalid inputs yield 400. CLI errors return a nonzero status and JSON.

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
