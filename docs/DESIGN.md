# State flow

Captured shadow observations and candidate archives are separate records. Observations describe the experiments used by reliability operators. Candidate archives define scores that the ranker can actually deliver. An operator can evaluate the archive's coverage under different head weights before activating a release.

- Evidence folds the most recent revision per capture, block and head. Conflicting current revisions exclude the affected observation. Superseded rows do not change the folded identity.
- The descriptive diagnostic publishes score-only summaries and availability counts; it intentionally reports raw widening without separating causes and remains unchanged.
- Variance evidence (`evidence/variance.py`) aligns the complete three-head blocks of one capture and inverts the three pairwise within-block difference variances into exact per-head independent variances after removing the shared block difficulty. Insufficient blocks, non-three-head runs and negative solved variances produce explicit non-releasable verdicts; negatives are never clamped. `evidence/certify.py` binds a releasable report to a generation-matching archive and a release whose weight heads are exactly the cap-passing heads.
- Catalog keeps immutable scores, group membership and hold status for each archive. Release plans refer to an archive checksum; evidence-bound releases additionally carry the evidence digest, cap and per-head variance snapshot.
- Plan preview reports changed heads, weights and coverage. Transitions advance the alias serial atomically; the single alias scope means only one plan is live at a time.
- The ranker calculates concrete candidates for a normalized request. It uses exact score arithmetic to resolve ties consistently. Receipts record the release, archive, heads and optional evidence binding they were computed from.
- Custody stores captures, variance reports, archive, plans, requests, commitments, results and the activation journal in SQLite. Each mutable step commits all of its state together. Requests and completed results are idempotent on identity.
- Acceptance stores a restartable commitment to the release active at acceptance (release/archive digests, heads, weights and evidence). Completion always ranks the committed plan, so later activations, rollbacks and process exits do not alter pending work. Bare request records from older databases are reported as `historical-commitment-missing`; an operator-mediated `migrate_request` attests the original release rather than guessing from the current alias.
- The gateway shares action routing between the command line and HTTP.

The normal governed cutover workflow is capture (stable and canary), archive both generations, release/activate the certified old three-head plan, accept the old three-head query, run `variance_evidence` on the new generation, create and activate the evidence-bound two-head restricted release, then complete the old and new queries. The executable `scripts/regression_delivery.py` replays this with real CLI processes and a live HTTP server; `scripts/run_regression.sh` runs the full unittest suite plus that script.

Files written by routine use are confined to the selected SQLite path. Monitor throughput with `bench` and replay order with `fuzz`.
