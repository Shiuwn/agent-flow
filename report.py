"""Produce a readable evidence bundle without rendering raw model text as markup."""

import unicodedata


def safe(text):
    return "".join(
        ch if ch in "\n\t" or not unicodedata.category(ch).startswith("C") else " "
        for ch in text
    )


def render(run):
    out = [
        f"Agent Flow · {run['id']} · {run['workflow']} · {run['state']}",
        f"工作目录  {run['path']}",
        f"分支      {run['branch']}",
        f"基线      {run['base']}",
        f"版本      {run['revision']}",
        f"补丁      {run['patch'] or '暂无'}",
        "",
        "原始需求",
        run["task"],
    ]
    if run.get("routing"):
        out.insert(1, "自动选流  " + run["routing"]["reason"])
    if run["error"]:
        out.extend(["", "阻塞原因", run["error"]])
    if run["feedback"]:
        out.extend(["", "修改意见与返工记录"])
        for item in run["feedback"]:
            out.append(item.get("text", "自动返工，原因见对应轮次的审查或测试报告。"))
    for r in run["reports"]:
        out.extend(
            [
                "",
                f"第 {r['cycle']} 轮 · {r['role']} · {r['status']} · {r['revision'][:12]}",
                r["report"],
            ]
        )
        out.extend("  证据  " + v for v in r["evidence"])
        out.extend("  未验证  " + v for v in r["unverified"])
    out.extend(["", "审批记录"])
    out.extend(
        e["action"] for e in run["history"] if e["action"].startswith(("approve ", "revise "))
    )
    if run["approval"]:
        out.extend(
            [
                "",
                "等待方案确认" if run["state"] == "plan" else "等待最终验收",
                f"审批版本  {run['approval']}",
                "仅以本人明确决定为准。工作流验收不触发合并或发布。",
            ]
        )
    return safe("\n".join(out)) + "\n"
