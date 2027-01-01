"""Local read-only workflow viewer. No HTTP action can approve or launch a run."""

import json
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import engine
from flow_config import ROOT


def server(port=0):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            if self.path == "/":
                data = (ROOT / "board.html").read_bytes()
                mime = "text/html"
            else:
                header = self.headers.get("Authorization", "")
                if not secrets.compare_digest(header.encode(), ("Bearer " + token).encode()):
                    return self.send_error(403)
                try:
                    if self.path == "/runs":
                        result = engine.status()
                    elif re.fullmatch(r"/runs/af-[0-9a-f]{12}", self.path):
                        result = engine.status(self.path.split("/")[-1], True)
                    else:
                        return self.send_error(404)
                except ValueError:
                    return self.send_error(404)
                data = json.dumps(result, ensure_ascii=False).encode()
                mime = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{http.server_port}"
    return http, f"http://{host}/#{token}"


def serve(port, open_browser):
    http, url = server(port)
    with http:
        print(url, flush=True)
        if open_browser:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
