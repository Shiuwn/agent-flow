"""Persist each transition. Never retry an interrupted model execution implicitly."""

import contextlib
import fcntl
import hashlib
import json
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import execution as ex
import routing
import tracking
from flow_config import HOME, ROOT, check


@contextlib.contextmanager
def db():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (
        contextlib.closing(sqlite3.connect(HOME / "runs.sqlite", timeout=10)) as conn,
        conn,
    ):
        conn.execute(
            "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY,body TEXT NOT NULL)"
        )
        yield conn


def save(conn, j, action):
    j["updated"] = time.time()
    j["history"].append(
        dict(
            at=j["updated"],
            state=j["state"],
            step=j["step"],
            action=action,
            revision=j["revision"],
            cycle=j["cycle"],
        )
    )
    conn.execute(
        "INSERT OR REPLACE INTO runs VALUES (?,?)",
        (j["id"], json.dumps(j, ensure_ascii=False)),
    )


def get(conn, key):
    row = conn.execute("SELECT body FROM runs WHERE id=?", (key,)).fetchone()
    check(row, "Unknown workflow run")
    return json.loads(row[0])


def card(j):
    keys = "id project workflow state step cycle path base branch revision updated error pause origin failures".split()
    return {
        **{k: j[k] for k in keys},
        "title": j["task"][:90],
        "routing": j.get("routing"),
        "source_dirty": j.get("source_dirty", False),
        "total_steps": len(j["cfg"]["steps"]),
        "stage": j["cfg"]["steps"][j["step"]],
        "reports": len(j["reports"]),
        "approval": j.get("approval"),
    }


def status(key="", full=False, origin=None):
    with db() as conn:
        if key:
            j = get(conn, key)
            check(not origin or j["origin"] == origin, "Run belongs to another adapter")
            return {
                **card(j),
                **(tracking.project(j) if full else {}),
                **(
                    {k: j[k] for k in ("task", "reports", "history", "feedback", "patch")}
                    if full
                    else {}
                ),
            }
        rows = [json.loads(body) for (body,) in conn.execute("SELECT body FROM runs")]
    return [
        card(j)
        for j in sorted(rows, key=lambda j: -j["updated"])
        if not origin or j["origin"] == origin
    ]


def enabled(j):
    return not j["lease"] or Path(j["lease"]).is_file()


def start(name, task, cwd, lease="", background=True):
    check(
        isinstance(task, str) and task.strip() and len(task) <= 20000,
        "Invalid requirement",
    )
    project = ex.root(cwd)
    name, cfg, route = routing.prepare(name, task, project.name)
    source_dirty = bool(ex.git(project, "status", "--porcelain", "--untracked-files=normal"))
    key = "af-" + secrets.token_hex(6)
    j = dict(
        id=key,
        task=task,
        project=str(project),
        source_dirty=source_dirty,
        workflow=name,
        routing=route,
        cfg=cfg,
        step=0,
        cycle=1,
        failures=0,
        pause=False,
        history=[],
        feedback=[],
        reports=[],
        error="",
        attempt=0,
        state="queued",
        lease=lease,
        origin="mc" if lease else "standalone",
        patch="",
    )
    check(enabled(j), "Plugin disabled")
    with db() as conn:
        j.update(ex.workspace(project, key))
        j["revision"] = ex.snapshot(j)[0]
        save(conn, j, "created")
    return launch(key, background)


def launch(key, background):
    if background:
        try:
            with (HOME / "workers.log").open("ab") as log:
                child = subprocess.Popen(
                    [sys.executable, str(ROOT / "agent-flow"), "_work", key],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
                threading.Thread(target=child.wait, daemon=True).start()
        except OSError as error:
            fail(key, error)
    else:
        work(key)
    return status(key)


def fail(key, error):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        j = get(conn, key)
        if j["state"] in ("queued", "running"):
            j.update(state="failed", error=str(error)[:700])
            save(conn, j, "executor failed; no auto-retry")


def gate(j, kind):
    j["state"] = kind
    material = {
        k: j[k]
        for k in (
            "id",
            "state",
            "step",
            "cycle",
            "revision",
            "reports",
            "task",
            "feedback",
            "cfg",
            "attempt",
        )
    }
    j["approval"] = hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()[
        :20
    ]


def return_for_changes(j, reason):
    j["feedback"].append(reason)
    j["cycle"] += 1
    writer = j["cfg"]["write"]
    j["step"] = writer if writer is not None and j["step"] >= writer else 0
    j["state"] = "queued"


def finish(j, results, after, patch, folder):
    step = j["step"]
    cfg = j["cfg"]
    writer = step == cfg["write"]
    for name, result in results.items():
        j["reports"].append(
            dict(
                role=name,
                step=step,
                cycle=j["cycle"],
                attempt=j["attempt"],
                revision=after,
                **result,
            )
        )
    if not writer and after != j["revision"]:
        j.update(
            state="failed",
            error="Read-only stage changed workspace. Restore the reviewed revision.",
        )
        return
    if writer:
        j["revision"] = after
        target = folder / "changes.patch"
        target.write_bytes(patch)
        j["patch"] = str(target)
    if any(r["status"] == "blocked" for r in results.values()):
        j["state"] = "blocked"
    elif any(r["status"] == "rework" for r in results.values()):
        j["failures"] += 1
        if (
            j["failures"] >= cfg["max_failures"]
            or cfg["write"] is None
            or step < cfg["write"]
        ):
            j["state"] = "decision"
        else:
            return_for_changes(j, {"reason": "rework", "findings": results})
    elif writer and not patch:
        j.update(state="blocked", error="Developer reported success without a patch")
    else:
        j["step"] += 1
        j["state"] = "queued"


def perform_role(job, role, folder):
    def mark(state):
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = get(conn, job["id"])
            if row["attempt"] != job["attempt"] or row["state"] != "running":
                return
            row["activity"][role]["state"] = state
            save(conn, row, role + " " + state)

    mark("running")
    try:
        result = ex.perform(job, role, folder)
    except Exception:
        mark("failed")
        raise
    mark("submitted")
    return result


def advance(key):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        j = get(conn, key)
        if j["state"] != "queued":
            return False
        if j["pause"] or not enabled(j):
            j.update(state="paused", pause=False)
            save(conn, j, "paused at boundary")
            return False
        group = j["cfg"]["steps"][j["step"]]
        if isinstance(group, str):
            gate(j, group)
            save(conn, j, "awaiting human approval")
            return False
        j.update(state="running", attempt=j["attempt"] + 1, error="")
        j["activity"] = {
            r: {"step": j["step"], "attempt": j["attempt"], "state": "queued"} for r in group
        }
        save(conn, j, "started " + ",".join(group))
    folder = HOME / "artifacts" / key / str(j["attempt"])
    check(ex.snapshot(j)[0] == j["revision"], "Workspace changed outside workflow")
    with ThreadPoolExecutor(max_workers=j["cfg"]["parallelism"]) as pool:
        futures = {r: pool.submit(perform_role, j, r, folder / r) for r in group}
        results = {r: f.result() for r, f in futures.items()}
    after, patch = ex.snapshot(j)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        j = get(conn, key)
        if j["workflow"] == "auto":
            check(j["revision"] == after, "Selector changed workspace")
            routing.choose(j, results["selector"])
        else:
            finish(j, results, after, patch, folder)
        save(conn, j, "collected " + ",".join(group))
    return True


def work(key):
    with db() as conn:
        get(conn, key)
    with (HOME / (key + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            while advance(key):
                pass
        except Exception as exc:
            fail(key, exc)


def owner_decision(request, *, background=True):
    """Terminal-only input. Compare the displayed snapshot under the writer lock."""
    action = request["action"]
    expected = request["expected"]
    message = request.get("message", "")
    check(isinstance(message, str) and len(message) <= 4000, "Invalid feedback")
    check(action in ("approve", "revise", "retry"), "Invalid owner action")
    check(
        isinstance(expected, dict)
        and set(expected)
        == {"id", "origin", "updated", "cycle", "state", "step", "revision", "approval"},
        "Incomplete decision snapshot",
    )
    lease = request.get("lease", "")
    check(
        isinstance(lease, str) and bool(lease) == (expected["origin"] == "mc"),
        "Wrong decision origin",
    )
    return decide(
        action,
        expected["id"],
        expected["approval"],
        message,
        lease,
        background,
        expected=expected,
    )


def decide(action, key, token="", message="", lease="", background=True, *, expected=None):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        j = get(conn, key)
        state = j["state"]
        if expected is not None:
            check(
                all(j.get(k) == v for k, v in expected.items()),
                "流程已变化，请返回收件箱重新查看",
            )
        if lease:
            check(j["origin"] == "mc" and Path(lease).is_file(), "Not an enabled MC run")
        check(state != "accepted", "Already accepted")
        if action == "pause":
            check(state in ("queued", "running"), "Not executing")
            j["pause"] = True
        elif action == "resume":
            check(state in ("paused", "queued", "running"), "Not paused or interrupted")
            if state == "running":
                with (HOME / (key + ".lock")).open("a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise ValueError("Worker still active") from None
                    j.update(
                        state="failed",
                        error="Worker interrupted. Inspect artifacts before retry.",
                    )
            else:
                j.update(
                    state="queued",
                    pause=False,
                    lease=lease,
                    origin="mc" if lease else "standalone",
                )
        elif action in ("approve", "revise"):
            check(
                state in ("plan", "owner") and token == j.get("approval"),
                "Wrong or stale approval",
            )
            check(
                ex.snapshot(j)[0] == j["revision"],
                "Workspace changed since review; approval refused",
            )
            j.pop("approval")
            if action == "approve":
                if state == "owner":
                    j["state"] = "accepted"
                else:
                    j.update(step=j["step"] + 1, state="queued")
            else:
                check(message.strip(), "Feedback required")
                return_for_changes(j, {"reason": "owner", "text": message})
            action += f" {state} {token}"
        elif action == "retry":
            check(state in ("decision", "failed", "blocked"), "Not awaiting intervention")
            check(message.strip(), "Explain retry or repair instructions")
            revision = ex.snapshot(j)[0]
            if revision != j["revision"]:
                check(
                    j["step"] == j["cfg"]["write"],
                    "Restore expected worktree before retry",
                )
                j["revision"] = revision
            if (
                state == "decision"
                or state == "blocked"
                and j["cfg"]["write"] is not None
                and j["step"] >= j["cfg"]["write"]
            ):
                return_for_changes(j, {"reason": "owner retry", "text": message})
            else:
                j["feedback"].append({"reason": "retry", "text": message})
                j.update(cycle=j["cycle"] + 1, state="queued")
            j.update(failures=0, error="")
        else:
            raise ValueError("Unknown action")
        if j["state"] == "queued" and action != "pause":
            j.update(lease=lease, origin="mc" if lease else "standalone")
        save(conn, j, action)
    return (
        launch(key, background) if j["state"] == "queued" and action != "pause" else card(j)
    )
