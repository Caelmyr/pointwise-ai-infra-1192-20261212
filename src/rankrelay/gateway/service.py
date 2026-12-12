"""HTTP adapter, sharing dispatch and transaction semantics with the CLI."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from rankrelay.common import canonical
from .application import Workbench
from .contracts import MAX_REQUEST_BYTES, ROUTES, decode, translate


def invoke(workbench, method, path, document):
    route = ROUTES.get((method, path))
    if route is None:
        return 404, {"error": "missing", "detail": "unknown route"}
    try:
        return 200, workbench.action(route.action, document)
    except (KeyError, ValueError) as error:
        status, category = translate(error)
        response = {"error": category, "detail": str(error)}
        code = getattr(error, "code", None)
        if code:
            response["code"] = code
        details = getattr(error, "details", None)
        if details is not None:
            response["details"] = details
        return status, response


def handler_factory(workbench):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RankRelay"
        def do_GET(self):
            self.dispatch({})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_REQUEST_BYTES:
                    raise ValueError("invalid content length")
                body = decode(self.rfile.read(size))
            except ValueError as error:
                self.reply(400, {"error": "invalid", "detail": str(error)})
                return
            self.dispatch(body)

        def dispatch(self, body):
            status, response = invoke(workbench, self.command, urlsplit(self.path).path, body)
            self.reply(status, response)

        def reply(self, status, body):
            content = canonical(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format, *args):
            return

    return Handler


def serve(path, host, port):
    with ThreadingHTTPServer((host, port), handler_factory(Workbench(path))) as server:
        server.serve_forever()
