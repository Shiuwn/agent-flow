"""Run the installed Codex CLI against a synthetic loopback Responses endpoint."""

import json
import os
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

requests = []


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        requests.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        result = json.dumps(
            {
                "status": "pass",
                "report": "isolated CLI fixture",
                "evidence": ["synthetic"],
                "unverified": [],
            }
        )
        if len(requests) == 1:
            result = json.dumps(
                {
                    "workflow": "research",
                    "reason": "Local read-only example",
                    "low_risk_fix": False,
                }
            )
        item = {
            "type": "message",
            "role": "assistant",
            "id": "msg_demo",
            "status": "completed",
            "content": [{"type": "output_text", "text": result, "annotations": []}],
        }
        events = [
            {
                "type": "response.created",
                "response": {"id": "resp_demo", "status": "in_progress"},
            },
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "content": [], "status": "in_progress"},
            },
            {
                "type": "response.output_text.delta",
                "item_id": "msg_demo",
                "output_index": 0,
                "content_index": 0,
                "delta": result,
            },
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_demo",
                    "status": "completed",
                    "output": [item],
                    "usage": {"input_tokens": 100, "output_tokens": 30, "total_tokens": 130},
                },
            },
        ]
        for event in events:
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())


with (
    tempfile.TemporaryDirectory() as temp,
    ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server,
):
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    root = Path(temp).resolve()
    repo = root / "fixture"
    repo.mkdir()
    codex = root / ".codex"
    codex.mkdir()
    home = root / "data"
    (codex / "config.toml").write_text(f"""model_provider="fixture"
model="gpt-5"
[model_providers.fixture]
name="Fixture"
base_url="http://127.0.0.1:{server.server_port}/v1"
wire_api="responses"
requires_openai_auth=false
supports_websockets=false
request_max_retries=0
stream_max_retries=0
""")
    env = {
        "HOME": str(root),
        "CODEX_HOME": str(codex),
        "AGENT_FLOW_HOME": str(home),
        "PATH": os.environ["PATH"],
        "LANG": "en_US.UTF-8",
        "NO_PROXY": "127.0.0.1",
        "TMPDIR": str(root),
        "USER": "fixture",
    }
    for args in (
        ["init", "-q"],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "demo",
        ],
    ):
        subprocess.run(["git", *args], check=True, cwd=repo, env=env)
    result = subprocess.run(
        [Path.home() / ".local/bin/agent-flow", "run", "Local test", "--wait"],
        cwd=repo,
        env=env,
        timeout=60,
        capture_output=True,
        text=True,
    )
    print(result.returncode, requests, result.stderr[-180:])
    if result.stdout:
        data = json.loads(result.stdout)
        print(data["state"], data["reports"])
        if data["state"] != "owner":
            for p in home.rglob("stderr.log"):
                print(p.read_text()[-650:])
        assert data["state"] == "owner" and data["reports"] == 2
        assert (
            data["workflow"] == "research"
            and data["routing"]["method"] == "selector"
            and len(requests) == 3
        )
    assert result.returncode == 0 and requests
    server.shutdown()
