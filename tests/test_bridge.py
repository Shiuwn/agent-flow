import json
import os
import subprocess
import sys
import tempfile
import unittest

from flow_config import ROOT


class BridgeTests(unittest.TestCase):
    def test_mcp(self):
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, AGENT_FLOW_HOME=td)
            calls = [
                ("initialize", {"protocolVersion": "2025-03-26"}),
                ("tools/list", {}),
                (
                    "tools/call",
                    {
                        "name": "flow_approve",
                        "arguments": {"id": "af-x", "token": "token"},
                    },
                ),
            ]
            response = subprocess.check_output(
                [sys.executable, ROOT / "agent-flow", "mcp"],
                text=True,
                env=env,
                input="".join(
                    json.dumps({"method": method, "params": params, "id": i}) + "\n"
                    for i, (method, params) in enumerate(calls)
                ),
            )
            answers = [json.loads(line)["result"] for line in response.splitlines()]
            self.assertEqual(answers[0]["serverInfo"]["name"], "agent_flow")
            names = {t["name"] for t in answers[1]["tools"]}
            self.assertIn("flow_run", names)
            self.assertNotIn("flow_approve", names)
            self.assertTrue(answers[2]["isError"])

    def test_plugin_protocol(self):
        result = subprocess.check_output(
            [sys.executable, ROOT / "agent-flow", "plugin-rpc"],
            input=json.dumps({"protocol": 1, "action": "manifest"}),
            text=True,
        )
        self.assertEqual(json.loads(result)["protocol"], 1)
