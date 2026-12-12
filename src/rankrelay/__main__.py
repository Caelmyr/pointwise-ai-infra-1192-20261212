"""Local operator entry point."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

from rankrelay.example import bench, demo, fuzz
from rankrelay.gateway.contracts import ACTIONS, decode
from rankrelay.gateway.service import Workbench, serve


def main():
    parser = ArgumentParser(prog="rankrelay")
    parser.add_argument("--db", type=Path, default=Path("relay.sqlite3"))
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("demo")
    timed = subs.add_parser("bench")
    timed.add_argument("--repetitions", type=int, default=24, choices=range(1, 2000), metavar="COUNT")
    stress = subs.add_parser("fuzz")
    stress.add_argument("--rounds", type=int, default=25, choices=range(1, 2001), metavar="COUNT")
    call = subs.add_parser("action")
    call.add_argument("action", choices=sorted(ACTIONS))
    call.add_argument("body", help="JSON object or - to read it from stdin")
    http = subs.add_parser("serve")
    http.add_argument("--host", default="127.0.0.1")
    http.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    try:
        if args.command == "serve":
            serve(args.db, args.host, args.port)
            return 0
        if args.command == "action":
            data = sys.stdin.buffer.read() if args.body == "-" else args.body.encode()
            output = Workbench(args.db).action(args.action, decode(data))
        elif args.command == "demo":
            output = demo(args.db)
        elif args.command == "bench":
            output = bench(args.repetitions)
        else:
            output = fuzz(args.rounds)
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, KeyError) as exc:
        payload = {"error": str(exc)}
        code = getattr(exc, "code", None)
        if code:
            payload["code"] = code
        details = getattr(exc, "details", None)
        if details is not None:
            payload["details"] = details
        print(json.dumps(payload, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
