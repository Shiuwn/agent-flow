"""Load operator-owned configuration only. Freeze it before running any role."""

import os
import re
from pathlib import Path

import yaml

from adapters import ADAPTERS

ROOT = Path(__file__).resolve().parent
HOME = Path(os.getenv("AGENT_FLOW_HOME", Path.home() / ".agent-flow")).expanduser().resolve()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load(name, optional=False):
    path = HOME / name
    if not path.is_file():
        path = ROOT / name
    if optional and not path.exists():
        return {}
    check(path.is_file(), f"Missing configuration: {name}")
    if name.endswith(".md"):
        value = path.read_text().strip()
        check(value, f"Empty role {name}")
        return value
    data = yaml.safe_load(path.read_text())
    check(isinstance(data, dict), f"Invalid YAML mapping: {name}")
    return data


def valid_name(name):
    check(
        isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name),
        "Invalid name",
    )
    return name


def compile_flow(name, project):
    cfg = load("config.yaml")
    flow = load(f"workflows/{valid_name(name)}.yaml")
    proj = load(f"projects/{valid_name(project)}.yaml", True)
    check(
        set(flow) == {"steps"} and isinstance(flow["steps"], list),
        "Expected workflow steps",
    )
    check(
        set(proj) <= {"roles", "context", "executors", "models"},
        "Unknown project setting",
    )
    for k, maximum in (
        ("parallelism", 16),
        ("max_failures", 10),
        ("timeout_seconds", 86400),
    ):
        check(type(cfg.get(k)) is int and 1 <= cfg[k] <= maximum, f"Invalid {k}")
    steps = []
    roles = {}
    for step in flow["steps"]:
        if isinstance(step, dict) and set(step) == {"approval"}:
            check(step["approval"] in ("plan", "owner"), "Unknown gate")
            steps.append(step["approval"])
            continue
        if isinstance(step, str):
            names = [step]
        else:
            check(isinstance(step, dict) and set(step) == {"parallel"}, "Unknown step")
            names = step["parallel"]
        check(
            isinstance(names, list)
            and names
            and all(isinstance(n, str) for n in names)
            and len(names) == len(set(names)),
            "Invalid role group",
        )
        check(
            "developer" not in names or len(names) == 1,
            "A writer cannot run in parallel",
        )
        for role in names:
            prompt = load(f"roles/{valid_name(role)}.md")
            key = proj.get("executors", {}).get(role, cfg["executor"])
            spec = cfg["executors"].get(key, {})
            cmd = spec.get("command")
            check(
                spec.get("type") in ADAPTERS
                and isinstance(cmd, list)
                and cmd
                and all(isinstance(s, str) and s for s in cmd),
                "Unknown executor or invalid argv",
            )
            roles[role] = {
                "prompt": prompt + "\n" + proj.get("roles", {}).get(role, ""),
                "executor": spec,
                "model": proj.get("models", {}).get(role),
            }
        steps.append(names)
    check(
        len(steps) >= 2 and steps[-1] == "owner" and steps.count("owner") == 1,
        "Final owner approval required",
    )
    check(steps.count("plan") <= 1 and isinstance(steps[0], list), "Invalid plan gate")
    write = next((i for i, g in enumerate(steps) if g == ["developer"]), None)
    if write is not None:
        check(
            steps.count(["developer"]) == 1 and write > 0,
            "Require an initial specification and a single developer stage",
        )
        for role in ("reviewer", "qa"):
            check(
                any(isinstance(g, list) and role in g for g in steps[write + 1 :]),
                f"Missing independent {role}",
            )
    if "plan" in steps:
        check(
            write is not None and steps.index("plan") == write - 1,
            "Plan approval must precede development",
        )
    return dict(
        steps=steps,
        roles=roles,
        write=write,
        context=proj.get("context", ""),
        **{k: cfg[k] for k in ("parallelism", "max_failures", "timeout_seconds")},
    )
