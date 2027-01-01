"""Read-only selection with deterministic limits on what may run next."""

import re
import unicodedata

from flow_config import check, compile_flow

CHOICES = ("research", "bugfix", "plan", "feature", "ui", "optimization", "billing")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "workflow": {"type": "string", "enum": list(CHOICES)},
        "reason": {"type": "string"},
        "low_risk_fix": {"type": "boolean"},
    },
    "required": ["workflow", "reason", "low_risk_fix"],
}


def limits(task):
    text = unicodedata.normalize("NFKC", task).lower()
    if re.search(
        r"只读(?!模式|字段|属性|文件|权限)|(?:只|仅)(?:做|进行)?(?:查|调查|调研|核实|核查|排查|分析|评估|看看|看一下)|不(?:要|用|许|能)?(?:动|改|写|修改|更改)(?:任何)?(?:代码|文件|配置|数据)|先不动|不做改动|read[ -]?only|investigate only|do not (edit|modify|change)|no (code )?changes",
        text,
    ):
        return "research", "用户限制为只读，禁止进入开发阶段"
    if re.search(
        r"扣费|计费|支付|扣款|充值|退款|余额|钱包|结算|billing|payment|refund|wallet", text
    ):
        return "billing", "资金相关变更需方案审批和独立成本审计"
    if re.search(
        r"数据库|迁移|权限|鉴权|生产|上线|部署|安全|先.{0,10}(方案|确认|审批)|sql|database|migration|security|permission|auth|production|deploy|plan first",
        text,
    ):
        return "plan", "需要先审批方案或涉及敏感改动"
    return None, None


def prepare(name, task, project):
    if name != "auto":
        return name, compile_flow(name, project), None
    limit, reason = limits(task)
    if limit == "research":
        cfg = compile_flow("research", project)
        check(cfg["write"] is None, "Read-only workflow cannot have a developer")
        return limit, cfg, {"reason": reason, "method": "guard"}
    cfg = compile_flow("auto", project)
    check(cfg["steps"] == [["selector"], "owner"], "Invalid auto selector")
    cfg["candidates"] = {n: compile_flow(n, project) for n in CHOICES}
    return name, cfg, {"method": "pending", "reason": "只读分析需求中"}


def choose(job, result):
    check(
        isinstance(result, dict)
        and set(result) == set(SCHEMA["required"])
        and result["workflow"] in CHOICES
        and isinstance(result["reason"], str)
        and result["reason"].strip()
        and type(result["low_risk_fix"]) is bool,
        "Invalid selector result. No development started.",
    )
    limit, reason = limits(job["task"])
    suggested = result["workflow"]
    chosen = suggested
    if limit == "research" or (limit and suggested != "research"):
        chosen = limit
    elif suggested == "bugfix" and (
        not result["low_risk_fix"]
        or not re.search(
            r"修复|修好|修一下|修正|改好|解决|修掉|\b(fix|repair|resolve)\b",
            job["task"],
            re.I,
        )
    ):
        chosen = "plan"
        reason = "未同时确认明确修复要求和低风险，先审批方案"
    cfg = job["cfg"]["candidates"][chosen]
    if chosen == "research":
        check(cfg["write"] is None, "Research must be read-only")
    elif chosen != "bugfix":
        check("plan" in cfg["steps"], "Selected workflow lacks plan approval")
    job.update(
        workflow=chosen,
        cfg=cfg,
        state="queued",
        step=0,
        routing={
            "method": "selector",
            "suggested": suggested,
            "reason": reason if chosen != suggested else result["reason"][:400],
        },
    )
