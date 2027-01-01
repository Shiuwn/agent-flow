import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import engine as e
import execution as ex
import flow_config as cfg

FAKE = """import json,os,sys,time
from pathlib import Path
role=os.environ['AGENT_FLOW_ROLE']
data=json.loads(sys.stdin.read().split('\\n')[-1])
assert role==data['role']
args=sys.argv
assert '--ephemeral' in args and '--no-subagents' in args
mode=args[args.index('--sandbox')+1]
assert mode==('workspace-write' if role=='developer' else 'read-only')
status='pass'
if role=='developer':
    Path('feature.txt').write_text('result'+str(len(data['feedback'])))
if role in ('qa','reviewer') and data['task']=='parallel':
    p=Path(os.environ['AGENT_FLOW_HOME'])
    (p/role).touch()
    for _ in range(80):
        if (p/('qa' if role=='reviewer' else 'reviewer')).exists():break
        time.sleep(.02)
    else:sys.exit(12)
if role=='qa' and data['task']=='loop':status='rework'
if role=='qa' and data['task']=='once' and not data['feedback']:status='rework'
if role=='reviewer' and data['task']=='mutate':Path('dirty').touch()
if data['task']=='crash':sys.exit(8)
if data['task']=='slow':time.sleep(.3)
d=dict(status=status,report='analysis '+role,evidence=['test'],unverified=['phone'] if data['task']=='unverified' else [])
if data['task']=='deferred' and role in ('pm','architect','designer'):
    d['unverified']=['later verification']
if data['task']=='deferred' and role=='architect':
    assert data['handoffs'][0]['unverified']==['later verification']
if role=='selector':
    assert mode=='read-only'
    assert 'workflow' in data['output_schema']['required']
    d=dict(workflow='bugfix',reason='简单缺陷',low_risk_fix=True)
    if data['task']=='unknown':d['workflow']='invalid'
Path(args[args.index('--output-last-message')+1]).write_text(json.dumps(d))
"""


class EngineTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name).resolve()
        self.home = root / "private"
        self.home.mkdir()
        for mod in (e, ex, cfg):
            self.enterContext(patch.object(mod, "HOME", self.home))
        self.enterContext(patch.dict(os.environ, AGENT_FLOW_HOME=str(self.home)))
        self.repo = root / "demo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "base",
        )
        fake = root / "fake.py"
        fake.write_text(FAKE)
        c = yaml.safe_load((cfg.ROOT / "config.yaml").read_text())
        c["executors"]["codex"]["command"] = [sys.executable, str(fake)]
        (self.home / "config.yaml").write_text(yaml.safe_dump(c))

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True)

    def run_flow(self, task="ok", name="bugfix"):
        return e.start(name, task, self.repo, background=False)

    def test_platform_without_codex(self):
        adapter = self.home / "platform.py"
        adapter.write_text("""import json, os, sys, shutil
from pathlib import Path
assert shutil.which("codex") is None
assert len(sys.argv) == 1
req = json.load(sys.stdin)
ctx = req["context"]
role = ctx["role"]
assert req["version"] == 1 and req["instructions"]
assert req["mode"] == ("workspace-write" if role == "developer" else "read-only")
assert role == os.environ["AGENT_FLOW_ROLE"]
if role == "selector":
    result = dict(workflow="plan", reason="spec", low_risk_fix=False)
else:
    if role == "developer":
        Path("new.txt").write_text("done")
    if role in ("reviewer", "qa"):
        assert Path("new.txt").read_text() == "done"
    result = dict(status="pass", report=role, evidence=["checked"], unverified=[])
assert set(result) == set(ctx["output_schema"]["required"])
print(json.dumps(result))
""")
        config = yaml.safe_load((self.home / "config.yaml").read_text())
        config.update(
            executor="platform",
            executors={
                "platform": {"type": "json-stdio", "command": [sys.executable, str(adapter)]}
            },
        )
        (self.home / "config.yaml").write_text(yaml.safe_dump(config))
        tools = self.home / "tools"
        tools.mkdir()
        (tools / "git").symlink_to(shutil.which("git"))
        with patch.dict(os.environ, PATH=str(tools)):
            job = self.run_flow("implement export", "auto")
            self.assertEqual(job["state"], "plan", job)
            for state in ("owner", "accepted"):
                job = e.decide("approve", job["id"], job["approval"], background=False)
                self.assertEqual(job["state"], state, job)

    def test_parallel_and_acceptance(self):
        j = self.run_flow("parallel")
        self.assertEqual(j["state"], "owner", j)
        self.assertFalse((self.repo / "feature.txt").exists())
        self.assertIn("feature.txt", Path(e.status(j["id"], True)["patch"]).read_text())
        result = e.decide("approve", j["id"], j["approval"], background=False)
        self.assertEqual(result["state"], "accepted")
        with self.assertRaises(ValueError):
            e.decide("approve", j["id"], j["approval"])

    def test_gate(self):
        j = self.run_flow("ok", "feature")
        self.assertEqual(j["state"], "plan", j)
        self.assertFalse((Path(j["path"]) / "feature.txt").exists())
        newer = e.decide("revise", j["id"], j["approval"], "more", background=False)
        with self.assertRaises(ValueError):
            e.decide("approve", j["id"], j["approval"])
        ready = e.decide("approve", j["id"], newer["approval"], background=False)
        self.assertEqual(ready["state"], "owner")
        (Path(j["path"]) / "feature.txt").write_text("changed")
        with self.assertRaises(ValueError):
            e.decide("approve", j["id"], ready["approval"])

    def test_rework(self):
        j = self.run_flow("once")
        self.assertEqual((j["cycle"], j["state"]), (2, "owner"))
        self.assertEqual(
            [r["role"] for r in e.status(j["id"], True)["reports"]].count("qa"), 2
        )
        result = e.decide("revise", j["id"], j["approval"], "fix", background=False)
        self.assertEqual(result["cycle"], 3)
        self.assertNotEqual(result["approval"], j["approval"])

    def test_bounded(self):
        j = self.run_flow("loop")
        self.assertEqual((j["state"], j["failures"]), ("decision", 3))
        with self.assertRaises(ValueError):
            e.decide("approve", j["id"], "")

    def test_guardrails(self):
        self.assertEqual(self.run_flow("unverified")["state"], "blocked")
        self.assertEqual(self.run_flow("mutate")["state"], "failed")
        self.assertEqual(self.run_flow("crash")["state"], "failed")
        self.assertEqual(self.run_flow("ok", "research")["state"], "owner")

    def test_detach(self):
        lease = self.home / "enabled"
        lease.touch()
        with patch.object(e, "launch", side_effect=lambda k, b: e.status(k)):
            j = e.start("bugfix", "ok", self.repo, str(lease))
        lease.unlink()
        e.work(j["id"])
        self.assertEqual(e.status(j["id"])["state"], "paused")
        self.assertEqual(e.decide("resume", j["id"], background=False)["state"], "owner")

    def test_background(self):
        j = e.start("bugfix", "slow", self.repo)
        e.decide("pause", j["id"])
        for _ in range(80):
            if e.status(j["id"])["state"] == "paused":
                break
            time.sleep(0.05)
        self.assertEqual(e.status(j["id"])["state"], "paused")

    def test_report_and_dirty_source(self):
        import report

        (self.repo / "outside").write_text("uncommitted")
        j = self.run_flow("test\x1b", "research")
        self.assertTrue(j["source_dirty"])
        self.assertFalse((Path(j["path"]) / "outside").exists())
        text = report.render(e.status(j["id"], True))
        self.assertIn(j["approval"], text)
        self.assertIn("reviewer", text)
        self.assertNotIn("\x1b", text)

    def test_roles_cannot_approve(self):
        j = self.run_flow("ok", "research")
        with patch.dict(os.environ, AGENT_FLOW_ROLE="reviewer"):
            p = subprocess.run(
                [sys.executable, cfg.ROOT / "agent-flow", "approve", j["id"], j["approval"]],
                check=False,
                capture_output=True,
            )
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(e.status(j["id"])["state"], "owner")

    def test_auto_selection(self):
        j = self.run_flow("修复不能修改头像的问题", "auto")
        self.assertEqual((j["workflow"], j["state"]), ("bugfix", "owner"), j)
        self.assertEqual(j["routing"]["method"], "selector")
        for task, want in [
            ("修复重复扣费", "billing"),
            ("修复数据库慢查询", "plan"),
            ("给我方案", "plan"),
        ]:
            x = self.run_flow(task, "auto")
            self.assertEqual((x["workflow"], x["state"]), (want, "plan"), x)
            self.assertFalse((Path(x["path"]) / "feature.txt").exists())

    def test_auto_cli(self):
        import json

        r = subprocess.check_output(
            [sys.executable, cfg.ROOT / "agent-flow", "run", "只查重复扣费的原因", "--wait"],
            cwd=self.repo,
            text=True,
        )
        j = json.loads(r)
        self.assertEqual((j["workflow"], j["state"]), ("research", "owner"))
        self.assertEqual(j["routing"]["method"], "guard")
        self.assertEqual(j["reports"], 2)

    def test_invalid_selection_fails_closed(self):
        j = self.run_flow("unknown", "auto")
        self.assertEqual(j["state"], "failed")
        self.assertFalse((Path(j["path"]) / "feature.txt").exists())

    def test_auto_mcp(self):
        import bridge

        with (
            patch("bridge.execution.root", return_value=self.repo),
            patch.object(e, "start") as start,
        ):
            bridge.invoke("flow_run", {"cwd": str(self.repo), "task": "新功能"})
            self.assertEqual(start.call_args.args[0], "auto")
        self.assertNotIn("workflow", bridge.definitions()[0]["inputSchema"]["required"])

    def test_owner_decision_stale_retry_and_approval(self):
        def submit(j, action, message="", lease=""):
            expected = {
                k: j[k]
                for k in (
                    "id",
                    "origin",
                    "updated",
                    "cycle",
                    "state",
                    "step",
                    "revision",
                    "approval",
                )
            }
            return e.owner_decision(
                {"action": action, "expected": expected, "message": message, "lease": lease},
                background=False,
            )

        j = self.run_flow("unverified")
        with self.assertRaises(ValueError):
            submit(j, "approve")
        newer = submit(j, "retry", "核对新的决策")
        self.assertEqual(newer["state"], "blocked")
        with self.assertRaises(ValueError):
            submit(j, "retry", "过期的回答")
        j = self.run_flow("ok", "plan")
        with self.assertRaises(ValueError):
            submit(j, "approve", lease="wrong")
        revised = submit(j, "revise", "先补充方案")
        with self.assertRaises(ValueError):
            submit(j, "approve")
        ready = submit(revised, "approve")
        self.assertEqual(ready["state"], "owner")
        self.assertEqual(submit(ready, "approve")["state"], "accepted")

    def test_managed_owner_decision_retains_lease(self):
        lease = self.home / "lease"
        lease.touch()
        j = e.start("research", "test", self.repo, str(lease), background=False)
        expected = {
            k: j[k]
            for k in (
                "id",
                "origin",
                "updated",
                "cycle",
                "state",
                "step",
                "revision",
                "approval",
            )
        }
        with self.assertRaises(ValueError):
            e.owner_decision({"action": "approve", "expected": expected}, background=False)
        reply = e.owner_decision(
            {"action": "approve", "expected": expected, "lease": str(lease)}, background=False
        )
        self.assertEqual((reply["origin"], reply["state"]), ("mc", "accepted"))

    def test_planning_handoff_stops_before_writes(self):
        j = self.run_flow("deferred", "feature")
        self.assertEqual((j["state"], j["step"]), ("plan", 2), j)
        self.assertFalse((Path(j["path"]) / "feature.txt").exists())
        reports = e.status(j["id"], True)["reports"]
        self.assertEqual(len(reports), 3)
        self.assertTrue(all(r["unverified"] and r["status"] == "pass" for r in reports))
