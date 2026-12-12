# RankRelay

RankRelay is a local workbench for shadow observations of ranking scores, release impact and verifiable ranking receipts. It uses the Python 3.11 standard library.

## Local Python

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m rankrelay --db /tmp/rankrelay.sqlite3 demo
PYTHONPATH=src python3 -m rankrelay bench --repetitions 24
PYTHONPATH=src python3 -m rankrelay fuzz --rounds 25
```

The demo installs a stable candidate archive, saves a descriptive observation audit, activates the ranking release and completes one three-head request. A second invocation reuses the same result. To see the available HTTP operations and their purposes, run the following command.

```bash
PYTHONPATH=src python3 -m rankrelay action routes '{}'
```

JSON actions accept a string argument or read a JSON object from standard input when the argument is `-`. Use the same path before `action` to work with state from multiple processes.

```bash
PYTHONPATH=src python3 -m rankrelay --db /tmp/rankrelay.sqlite3 serve --port 8080
```

See [the API specification](docs/SPEC.md) and [data design](docs/DESIGN.md) for the state model.

## Independent variance evidence and governed cutover

The new evidence path separates each scoring head's **independent** fluctuation from the shared, unobserved block difficulty. It aligns the complete three-head blocks of one capture (at least 8), cancels the common block term with pairwise within-block differences and inverts the three difference variances into exact per-head variances. Negative estimates are rejected as model-incompatible and never clamped; a head passes the operator cap when its variance is `<=` the cap (equality passes).

```bash
DB=/tmp/rankrelay-evidence.sqlite3
export PYTHONPATH=src
rm -f "$DB"
# Synthesize the same-case eight-block observations and the two candidate sets.
python3 - <<'PY'
import json, sys
sys.path.insert(0, "src")
from rankrelay.example import trial, candidates
for name, payload in (("stable-trial", trial("stable")), ("canary-trial", trial("canary")),
                      ("stable-candidates", candidates("stable")),
                      ("canary-candidates", candidates("canary"))):
    with open(f"/tmp/{name}.json", "w") as handle:
        json.dump(payload, handle)
PY
python3 -m rankrelay --db "$DB" action capture - < /tmp/canary-trial.json
python3 -m rankrelay --db "$DB" action archive - < /tmp/canary-candidates.json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])'
# The evidence call itself:
python3 -m rankrelay --db "$DB" action variance_evidence \
  '{"capture":"<canary capture digest>","max_variance":4}'
# -> variances audio=1, blend=25, visual=1; healthy_heads=["audio","visual"]
python3 -m rankrelay --db "$DB" action evidence_release \
  '{"id":"canary-restricted","evidence":"<report digest>","archive":"<canary archive digest>","weights":{"audio":1,"visual":1}}'
python3 -m rankrelay --db "$DB" action activate '{"release":"canary-restricted","previous_serial":1}'
```

Actions accept `-` as the body to read JSON from stdin; every CLI invocation is a separate process against the same SQLite file.

The implemented delivery strategy is the **restricted cutover**: the certified old stable three-head plan stays fixed for requests accepted before the switch (their durable commitment keeps `steel` first even after the alias moves), while new two-head requests on the evidence-bound canary plan rank `glass` first and new three-head requests return `unavailable` with the available head list. The alias always publishes exactly one plan.

The complete scenario — including accepting an old three-head query before the switch, switching from another process, completing both old and new queries, replay/conflict semantics, legacy-request migration and a live HTTP check — is the executable regression:

```bash
bash scripts/run_regression.sh        # full unittest suite + scripts/regression_delivery.py
python3 scripts/regression_delivery.py # only the real-CLI/HTTP end-to-end scenario (28 checks)
```

The new HTTP paths are `POST /variance-evidence`, `POST /evidence-release`, `POST /evidence-check`, `POST /commitment`, `POST /legacy-requests` and `POST /migrate-request` (with alias paths listed in `docs/SPEC.md`).

## Optional Docker Compose

Use `docker compose up --build` to start the single local service.
