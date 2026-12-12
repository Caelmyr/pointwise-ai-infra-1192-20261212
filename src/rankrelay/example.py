"""Deterministic fixture and operational command helpers."""
from itertools import product
from pathlib import Path
import random
import statistics
from tempfile import TemporaryDirectory
import time
import tracemalloc

from rankrelay.evidence.service import capture
from rankrelay.gateway.service import Workbench

HEADS = ("audio", "visual", "blend")


def trial(generation="stable", repetitions=1):
    metadata = {"generation": generation, "capture": f"{generation}-r1",
                "protocol": "shadow-paired", "heads": list(HEADS)}
    deliveries = []
    for number, signs in enumerate(list(product((-1, 1), repeat=3)) * repetitions):
        perturbation = tuple(sign * magnitude for sign, magnitude in
                             zip(signs, (1, 1, 1 if generation == "stable" else 5)))
        for head, delta in zip(HEADS, perturbation):
            deliveries.append({"capture": metadata["capture"], "block": f"b{number}",
                               "head": head, "revision": 1, "value": number * 10**12 + delta})
    return {"run": metadata, "deliveries": deliveries}


def candidates(generation):
    rows = {"stable": ((8,9,7), (4,4,4)), "canary": ((3,4,99), (9,8,-99))}
    return {"archive": {"generation": generation, "serial": 1,
            "items": [{"key": key, "scores": dict(zip(HEADS, scores))}
                      for key, scores in zip(("steel", "glass"), rows[generation])]},
            "heads": list(HEADS)}


def install_fixture(workbench, generation, suffix=None, heads=HEADS):
    archive = workbench.action("archive", candidates(generation))
    release = {"id": suffix or generation, "archive": archive["digest"],
               "weights": dict.fromkeys(heads, 1)}
    return workbench.action("release", release)


def demo(path):
    workbench = Workbench(path)
    record = workbench.action("capture", trial())
    summary = workbench.action("summary", {"capture": record["capture"], "limits": {
        "minimum": 4, "allowed_variance": "10000000000000000000000000"}})
    release = install_fixture(workbench, "stable")
    active = workbench.action("active", {})["active"]
    if not active or active["release"] != release["id"]:
        active = workbench.action("activate", {"release": release["id"]})
    workbench.action("accept", {"request": "normal-demo", "min_heads": 3})
    outcome = workbench.action("complete", {"request": "normal-demo"})
    return {"capture": record, "audit": summary, "active": active, "ranking": outcome}


def bench(repetitions):
    sample = trial(repetitions=repetitions)
    elapsed = []
    tracemalloc.start()
    try:
        for _ in range(5):
            started = time.perf_counter()
            capture(sample["run"], sample["deliveries"])
            elapsed.append(time.perf_counter() - started)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"rows": len(sample["deliveries"]), "runs": len(elapsed),
            "rows_per_sec": len(sample["deliveries"]) / statistics.mean(elapsed),
            "p95_ms": sorted(elapsed)[-1] * 1000, "peak_bytes": peak}


def fuzz(rounds):
    generator = random.Random(1957)
    sample = trial("canary")
    expected = capture(sample["run"], sample["deliveries"])["digest"]
    for _ in range(rounds):
        data = list(sample["deliveries"])
        data.extend(generator.sample(data, min(len(data), 4)))
        generator.shuffle(data)
        if capture(sample["run"], data)["digest"] != expected:
            raise ValueError("capture changed after replay and order perturbation")
    with TemporaryDirectory() as temporary:
        result = demo(Path(temporary) / "test.sqlite3")
    return {"rounds": rounds, "stable_capture": expected,
            "normal_receipt": result["ranking"]["receipt"]}
