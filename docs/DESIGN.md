# State flow

Captured shadow observations and candidate archives are separate records. Observations describe the experiments used by reliability operators. Candidate archives define scores that the ranker can actually deliver. An operator can evaluate the archive's coverage under different head weights before activating a release.

- Evidence folds the most recent revision per capture, block and head. Conflicting current revisions exclude the affected observation. Superseded rows do not change the folded identity.
- Diagnostic publishes descriptive score summaries, availability counts and changes across comparable protocols.
- Catalog keeps immutable scores, group membership and hold status for each archive. Release plans refer to an archive checksum.
- Plan preview reports changed heads, weights and coverage. Transitions advance the alias serial atomically.
- The ranker calculates concrete candidates for a normalized request. It uses exact score arithmetic to resolve ties consistently.
- Custody stores captures, archive, plans, requests, results and the activation journal in SQLite. Each mutable step commits all of its state together. Requests and completed results are idempotent on identity.
- The gateway shares action routing between the command line and HTTP.

The normal workflow is capture, inspect, summarize, archive, release, activate, accept, complete. Observations remain separate from request-time ranking scores. The accepted request and the result have separate records. In the current workflow the worker selects the active release when it completes an accepted request.

Files written by routine use are confined to the selected SQLite path. Monitor throughput with `bench` and replay order with `fuzz`.
