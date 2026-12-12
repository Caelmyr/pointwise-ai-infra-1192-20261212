#!/usr/bin/env python3
"""RankRelay 可执行端到端回归：独立波动辨因 + 证据驱动的排序发布交割。

本脚本只用 Python 3.11 标准库，并通过真实的 `python -m rankrelay action ...`
子进程（每个 CLI 调用都是独立进程，共享同一个 SQLite 文件）复现题目场景：

  1. 用 rankrelay.example.trial("stable"/"canary") 合成同案八块三头观察；
  2. 对两个采集代分别给出独立波动方差（上限 4，等于上限符合）；
  3. 旧 stable 三头计划先受理一个三头请求但不完成；
  4. 在“另一个进程”中用 canary 证据创建 audio+visual 受限计划并合法激活；
  5. 完成旧三头请求 -> 仍按受理时计划算出 steel 第一；
  6. 新两头请求 -> glass 第一；新三头请求 -> 明确 unavailable；
  7. 相同请求 ID+载荷重送返回原承诺；载荷冲突被拒绝；
  8. 再启动真实 HTTP 服务，经 /variance-evidence 与 /accept、/complete 复核。

运行：
    python3 scripts/regression_delivery.py
退出码 0 表示全部断言通过。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from rankrelay.example import candidates, trial  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    CHECKS.append((label, bool(condition), detail))
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {label}" + (f" -- {detail}" if detail and not condition else ""))


def environment() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def cli(db: Path, action: str, body: dict, *, expect_rc: int = 0) -> tuple[dict | None, subprocess.CompletedProcess]:
    proc = subprocess.run(
        [sys.executable, "-m", "rankrelay", "--db", str(db), "action", action,
         json.dumps(body, ensure_ascii=False)],
        cwd=str(ROOT), env=environment(), capture_output=True, text=True)
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"CLI {action} expected rc={expect_rc} got {proc.returncode}\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}")
    payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    return payload, proc


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_request(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def wait_health(url: str, deadline: float = 15.0) -> None:
    started = time.monotonic()
    last_error = None
    while time.monotonic() - started < deadline:
        try:
            status, _ = http_request("GET", url + "/healthz")
            if status == 200:
                return
        except (urllib.error.URLError, ConnectionError, json.JSONDecodeError) as exc:
            last_error = exc
        time.sleep(0.25)
    raise RuntimeError(f"HTTP server did not become healthy: {last_error}")


def run_cli_scenario(work: Path) -> None:
    print("\n=== 1) 真实 CLI 子进程：证据 -> 切版 -> 待完成承诺交割 ===")
    db = work / "cli-delivery.sqlite3"

    stable_sample = trial("stable")
    canary_sample = trial("canary")
    stable_capture = cli(db, "capture", stable_sample)[0]["capture"]
    canary_capture = cli(db, "capture", canary_sample)[0]["capture"]
    check("两个采集代各自落库为独立 capture",
          stable_capture != canary_capture, f"{stable_capture[:12]} vs {canary_capture[:12]}")

    stable_archive = cli(db, "archive", candidates("stable"))[0]
    canary_archive = cli(db, "archive", candidates("canary"))[0]
    check("两套原始候选档案保存且摘要各含 2 个候选",
          stable_archive["summary"]["candidates"] == 2
          and canary_archive["summary"]["candidates"] == 2)

    cli(db, "release", {"id": "stable-three", "archive": stable_archive["digest"],
                         "weights": {"audio": 1, "visual": 1, "blend": 1}})
    activated_old = cli(db, "activate", {"release": "stable-three"})[0]
    check("旧已核三头计划激活为 serial 1", activated_old["serial"] == 1)

    accepted_old = cli(db, "accept", {"request": "old-three", "min_heads": 3})[0]
    check("旧三头查询在旧计划下受理并绑定承诺",
          accepted_old["commitment"]["release"] == "stable-three"
          and accepted_old["commitment"]["heads"] == ["audio", "blend", "visual"])

    stable_evidence = cli(db, "variance_evidence",
                            {"capture": stable_capture, "max_variance": 4})[0]
    canary_evidence = cli(db, "variance_evidence",
                          {"capture": canary_capture, "max_variance": 4})[0]

    check("stable 八块完整、结论相容、三头方差均为 1",
          stable_evidence["verdict"] == "compatible"
          and stable_evidence["identity"]["aligned_block_count"] == 8
          and {h: v["variance"] for h, v in stable_evidence["variances"].items()}
          == {"audio": "1", "blend": "1", "visual": "1"}
          and stable_evidence["healthy_heads"] == ["audio", "blend", "visual"])

    check("canary 去除公共块难度后 audio/visual=1、blend=25",
          canary_evidence["verdict"] == "compatible"
          and {h: v["variance"] for h, v in canary_evidence["variances"].items()}
          == {"audio": "1", "blend": "25", "visual": "1"}
          and canary_evidence["healthy_heads"] == ["audio", "visual"]
          and [b["head"] for b in canary_evidence["blocked_heads"]] == ["blend"],
          json.dumps(canary_evidence["variances"], ensure_ascii=False))

    # 上限等于方差时仍符合（用稳定头方差 1 对 cap 1 复核同一机制）。
    equal_cap = cli(db, "variance_evidence",
                     {"capture": canary_capture, "max_variance": "1"} )[0]
    check("方差等于上限 1 仍判定符合（audio/visual）",
          equal_cap["healthy_heads"] == ["audio", "visual"]
          and equal_cap["variances"]["audio"]["at_or_below_limit"] is True)

    restricted = cli(db, "evidence_release", {
        "id": "canary-restricted", "evidence": canary_evidence["digest"],
        "archive": canary_archive["digest"],
        "weights": {"audio": 1, "visual": 1}})[0]
    check("证据绑定的受限计划头集合与健康头完全一致且版本链一致",
          restricted["evidence_binding"]["evidence"] == canary_evidence["digest"]
          and restricted["evidence_binding"]["archive"] == canary_archive["digest"]
          and restricted["evidence_binding"]["healthy_heads"] == ["audio", "visual"]
          and restricted["consistency"]["consistent"] is True)

    # 关键步骤：切换发生在“另一个进程”（每个 cli 调用本身就是新进程）。
    activated_new = cli(db, "activate",
                         {"release": "canary-restricted", "previous_serial": 1})[0]
    check("同一别名合法切换到受限计划 serial 2（未同时激活两套）",
          activated_new["serial"] == 2 and activated_new["release"] == "canary-restricted")
    active_now = cli(db, "active", {})[0]["active"]
    check("别名当前唯一指向 canary-restricted", active_now["release"] == "canary-restricted")

    old_receipt = cli(db, "complete", {"request": "old-three"})[0]
    check("切版后完成旧待办三头请求：仍按受理时 stable 计划 -> steel 第一",
          old_receipt["status"] == "served"
          and old_receipt["items"][0]["key"] == "steel"
          and old_receipt["items"][0]["score"] == "8"
          and old_receipt["release"] == "stable-three"
          and old_receipt["generation"] == "stable"
          and old_receipt["heads"] == ["audio", "blend", "visual"])

    cli(db, "accept", {"request": "new-two", "min_heads": 2})
    new_two = cli(db, "complete", {"request": "new-two"})[0]
    check("受限新版两头请求 -> canary 候选 glass 第一（8.5）",
          new_two["status"] == "served"
          and new_two["items"][0]["key"] == "glass"
          and new_two["items"][0]["score"] == "8.5"
          and new_two["generation"] == "canary"
          and new_two["heads"] == ["audio", "visual"]
          and new_two["evidence"]["evidence"] == canary_evidence["digest"])

    cli(db, "accept", {"request": "new-three", "min_heads": 3})
    new_three = cli(db, "complete", {"request": "new-three"})[0]
    check("受限计划下新三头请求明确不可用（不降级、不混用 blend）",
          new_three["status"] == "unavailable" and new_three["items"] == []
          and new_three["details"]["reason"] == "not-enough-heads"
          and new_three["details"]["available_heads"] == ["audio", "visual"])

    replayed = cli(db, "accept", {"request": "old-three", "min_heads": 3})[0]
    check("相同请求 ID+相同载荷重送返回原受理承诺",
          replayed["replayed"] is True
          and replayed["commitment"]["release"] == "stable-three"
          and replayed["completed"] is True)
    receipt_again = cli(db, "receipt", {"request": "old-three"})[0]
    check("receipt 读取与 complete 既有结果一致", receipt_again == old_receipt)

    conflict_proc = subprocess.run(
        [sys.executable, "-m", "rankrelay", "--db", str(db), "action", "accept",
         json.dumps({"request": "old-three", "min_heads": 3, "top": 2})],
        cwd=str(ROOT), env=environment(), capture_output=True, text=True)
    check("相同请求 ID 的载荷冲突被拒绝（CLI 非零退出 + JSON 错误）",
          conflict_proc.returncode == 2 and "different payload" in conflict_proc.stderr)

    route_list = cli(db, "routes", {})[0]["routes"]
    route_paths = {row["path"] for row in route_list}
    check("路由表包含新证据与交割操作",
          {"/variance-evidence", "/evidence-release", "/evidence-check",
           "/commitment", "/legacy-requests", "/migrate-request"} <= route_paths)


def run_http_scenario(work: Path) -> None:
    print("\n=== 2) 真实 HTTP 服务：新路径与同一业务输入的交割 ===")
    db = work / "http-delivery.sqlite3"
    port = free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "rankrelay", "--db", str(db), "serve",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT), env=environment(),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        wait_health(base)
        status, health = http_request("GET", base + "/healthz")
        check("GET /healthz 200", status == 200 and health.get("healthy") is True)

        status, routes = http_request("GET", base + "/routes")
        paths = {row["path"] for row in routes["routes"]}
        check("GET /routes 列出 /variance-evidence 与 /evidence-release",
              status == 200 and "/variance-evidence" in paths
              and "/evidence-release" in paths)

        status, captured = http_request("POST", base + "/capture", trial("canary"))
        check("HTTP POST /capture 合成八块 canary 观察",
              status == 200 and captured["counts"]["complete"] == 8)
        status, archive = http_request("POST", base + "/archive", candidates("canary"))
        check("HTTP POST /archive 保存 canary 候选档案", status == 200 and archive["summary"]["candidates"] == 2)

        status, evidence = http_request("POST", base + "/variance-evidence",
                                        {"capture": captured["capture"], "max_variance": 4})
        check("HTTP POST /variance-evidence 给出 audio/visual 健康名单",
              status == 200 and evidence["healthy_heads"] == ["audio", "visual"]
              and evidence["variances"]["blend"]["variance"] == "25")

        status, release = http_request("POST", base + "/evidence-release", {
            "id": "http-canary-restricted", "evidence": evidence["digest"],
            "archive": archive["digest"], "weights": {"audio": 1, "visual": 1}})
        check("HTTP POST /evidence-release 发布证据绑定受限计划",
              status == 200 and release["consistency"]["consistent"] is True)

        status, activated = http_request("POST", base + "/activate",
                                          {"release": "http-canary-restricted"})
        check("HTTP POST /activate 激活唯一别名计划", status == 200 and activated["serial"] == 1)

        status, _ = http_request("POST", base + "/accept",
                                  {"request": "http-two", "min_heads": 2})
        check("HTTP POST /accept 受理两头查询", status == 200)
        status, result = http_request("POST", base + "/complete", {"request": "http-two"})
        check("HTTP /complete 两头查询首项 glass",
              status == 200 and result["items"][0]["key"] == "glass"
              and result["generation"] == "canary")

        http_request("POST", base + "/accept", {"request": "http-three", "min_heads": 3})
        status, unavailable = http_request("POST", base + "/complete",
                                            {"request": "http-three"})
        check("HTTP /complete 三头查询明确 unavailable",
              status == 200 and unavailable["status"] == "unavailable"
              and unavailable["details"]["available_heads"] == ["audio", "visual"])

        status, bad = http_request("POST", base + "/variance-evidence",
                                    {"capture": captured["capture"], "max_variance": -2})
        check("HTTP 非法方差上限返回 400", status == 400 and bad["error"] == "invalid")
    finally:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=8)
        if server.returncode not in (0, -15):
            print("server stderr:", server.stderr.read()[:2000])


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="rankrelay-regression-"))
    print(f"工作目录: {work}")
    try:
        run_cli_scenario(work)
        run_http_scenario(work)
    except Exception as exc:  # noqa: BLE001 - regression harness reports any failure
        print(f"\n回归脚本异常中止: {type(exc).__name__}: {exc}")
        print(f"保留工作目录供排查: {work}")
        return 1

    failed = [label for label, ok, _ in CHECKS if not ok]
    print(f"\n合计 {len(CHECKS)} 项检查，失败 {len(failed)} 项。")
    if failed:
        for label in failed:
            print(f"  FAILED: {label}")
        print(f"工作目录保留: {work}")
        return 1
    print("全部回归检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
