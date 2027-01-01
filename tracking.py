"""Build the same read model for CLI, MC and the local viewer. No migrations."""

import re

LABELS = {
    "selector": "流程选择",
    "pm": "产品经理",
    "architect": "架构师",
    "designer": "设计师",
    "developer": "开发工程师",
    "reviewer": "代码审查",
    "qa": "独立 QA",
    "acceptance": "产品验收",
    "researcher": "调研员",
    "performance": "性能验收",
    "cost-auditor": "成本审计",
    "plan": "方案审批",
    "owner": "最终验收",
}
STATES = {
    "running": "执行中",
    "queued": "排队中",
    "blocked": "需补充",
    "failed": "执行失败",
    "decision": "待决策",
    "paused": "已暂停",
    "plan": "待审批",
    "owner": "待验收",
    "accepted": "已验收",
    "done": "已完成",
    "pending": "未开始",
    "pass": "通过",
    "rework": "需返工",
    "waiting": "等待确认",
    "submitted": "已交付",
}
ITEM = re.compile(
    r"^\s*(?:[-*+]\s+|#{1,5}\s+|\d+[.)]\s+)?(?:\*\*)?((AC|B|T)[-]?\d{1,4})(?=[\s.:：、。)）*\-]|$)",
    re.I,
)


def extract(text):
    items = []
    for line in text.splitlines():
        m = ITEM.match(line)
        if m:
            code, kind = m.groups()
            items.append(
                {
                    "code": code.upper(),
                    "kind": kind.upper(),
                    "text": line[m.end() :].lstrip(" *：:、.-）)"),
                }
            )
        elif items and line.startswith(("  ", "\t")) and line.strip():
            items[-1]["text"] += "\n" + line.strip()
    return items


def project(j):
    """Indices point to immutable role reports, never to a future or stale iteration."""
    pipeline = []
    selected = []
    steps = j["cfg"]["steps"]
    for i, group in enumerate(steps):
        gate = isinstance(group, str)
        current = i == j["step"]
        state = (
            "done"
            if i < j["step"] or j["state"] == "accepted"
            else j["state"]
            if current
            else "pending"
        )
        members = []
        for role in [group] if gate else group:
            progress = j.get("activity", {}).get(role, {}) if current else {}
            refs = [
                idx
                for idx, r in enumerate(j["reports"])
                if r["step"] == i and r["role"] == role
            ]
            idx = refs[-1] if refs else None
            if i > j["step"] or (
                current and idx is not None and j["reports"][idx]["attempt"] != j["attempt"]
            ):
                idx = None
            if current and state in ("paused", "queued"):
                idx = None
            if idx is not None:
                selected.append(idx)
            member_state = state
            if current and not gate:
                if idx is not None:
                    member_state = j["reports"][idx]["status"]
                elif (
                    progress.get("step") == i
                    and progress.get("attempt") == j["attempt"]
                    and state in ("running", "failed")
                ):
                    member_state = progress["state"]
            members.append(
                {
                    "role": role,
                    "name": LABELS.get(role, role),
                    "state": member_state,
                    "report": idx,
                    "history": refs,
                }
            )
        pipeline.append({"index": i, "state": state, "gate": gate, "members": members})
    items = {}
    for idx in selected:
        r = j["reports"][idx]
        if r["role"] not in ("pm", "architect", "designer", "researcher"):
            continue
        for item in extract(r["report"]):
            if item["kind"] == "B" and r["status"] == "pass":
                continue
            items.setdefault(item["code"], {**item, "report": idx, "role": r["role"]})
    return {"pipeline": pipeline, "items": list(items.values())}


def tree(run):
    from report import safe

    out = [
        f"{run['id']} · {run['workflow']} · {STATES.get(run['state'], run['state'])}",
        run["task"],
    ]
    for step in run["pipeline"]:
        for n, r in enumerate(step["members"]):
            prefix = (
                "→ " if run["step"] == step["index"] and run["state"] != "accepted" else "  "
            )
            out.append(
                f"{prefix}{step['index'] + 1}. {r['name']}  {STATES.get(r['state'], r['state'])}"
            )
    for item in run["items"]:
        out.append(f"{item['code']}  {item['text']}")
    return safe("\n".join(out))
