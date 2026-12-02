from __future__ import annotations

import hashlib
import random
import uuid
from datetime import datetime

# Every number below is produced by a deterministic pseudo random generator so
# the same tenant, period and data revision always yield the same table. The
# real implementation reads the evaluation warehouse; this module is the
# documented integration point for the S5-EVAL data tickets.

FAILURE_MODE_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("FM-01", "答案依据缺失", "回答引用了检索语料中不存在的条款，需要补充引用校验。"),
    ("FM-02", "检索遗漏", "相关知识片段没有进入前 k 条召回结果。"),
    ("FM-03", "角色范围越界", "其他会员企业的数据行出现在结果中。"),
    ("FM-04", "话术偏移", "回复语气偏离客服话术规范。"),
    ("FM-05", "转人工超时", "转人工等待时间超过服务等级目标。"),
)


def _rng(*parts: str) -> random.Random:
    seed = int.from_bytes(hashlib.sha256("|".join(parts).encode("utf-8")).digest()[:8], "big")
    return random.Random(seed)


def build_metrics(
    org_id: uuid.UUID, period_start: datetime, data_revision: int = 1
) -> dict:
    rng = _rng(str(org_id), period_start.strftime("%Y-%m"), str(data_revision))
    total_cases = 1200 + rng.randrange(0, 600)
    evaluated = int(total_cases * 0.93)
    grounded_rate = round(88.0 + rng.random() * 9.0, 2)
    latency_ms = 620 + rng.randrange(0, 260)
    unresolved = rng.randrange(4, 26)
    violations = rng.randrange(0, 7)
    rows = [
        {"key": "total_cases", "label": "评测样本总数", "value": total_cases, "unit": "条"},
        {"key": "evaluated_cases", "label": "完成评测样本", "value": evaluated, "unit": "条"},
        {"key": "grounded_rate", "label": "答案有据率", "value": grounded_rate, "unit": "%"},
        {"key": "avg_latency_ms", "label": "平均响应时延", "value": latency_ms, "unit": "毫秒"},
        {"key": "unresolved_handoffs", "label": "未闭环转人工", "value": unresolved, "unit": "条"},
        {"key": "policy_violations", "label": "规范违反", "value": violations, "unit": "条"},
    ]
    return {"rows": rows, "total_cases": total_cases, "data_revision": data_revision}


def build_failure_modes(
    org_id: uuid.UUID, period_start: datetime, metrics: dict, data_revision: int = 1
) -> list[dict]:
    rng = _rng(str(org_id), period_start.strftime("%Y-%m"), str(data_revision), "modes")
    total_cases = int(metrics.get("total_cases", 0)) or 1
    weights = [rng.uniform(0.5, 3.0) for _ in FAILURE_MODE_CATALOG]
    weight_sum = sum(weights) or 1.0
    budget = max(6, int(total_cases * 0.045))
    modes: list[dict] = []
    for (code, name, description), weight in zip(FAILURE_MODE_CATALOG, weights):
        occurrences = max(1, int(budget * weight / weight_sum))
        modes.append(
            {
                "code": code,
                "name": name,
                "description": description,
                "occurrences": occurrences,
                "share_pct": round(occurrences * 100.0 / total_cases, 2),
            }
        )
    return modes
