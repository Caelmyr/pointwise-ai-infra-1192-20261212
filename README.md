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

## Optional Docker Compose

Use `docker compose up --build` to start the single local service.
