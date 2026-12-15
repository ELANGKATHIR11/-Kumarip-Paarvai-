"""AgentOps Observability & Telemetry Aggregator for the 5-Agent LangGraph Workforce."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, round((pct / 100.0) * (len(sorted_vals) - 1))))
    return round(float(sorted_vals[idx]), 2)


def summarize_agentops_metrics(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-agent and fleet-wide AgentOps telemetry from persisted `agent_runs`."""
    total_runs = len(runs)
    completed = sum(1 for r in runs if str(r.get("status", "")).upper() == "COMPLETED")
    all_latencies = sorted(float(r.get("durationMs") or r.get("latency_ms") or 0.0) for r in runs)

    by_agent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in runs:
        name = str(r.get("agentName") or r.get("agent_name") or "UNKNOWN_AGENT")
        by_agent[name].append(r)

    per_agent_stats: list[dict[str, Any]] = []
    for agent_name, items in sorted(by_agent.items()):
        lats = sorted(float(x.get("durationMs") or x.get("latency_ms") or 0.0) for x in items)
        succ = sum(1 for x in items if str(x.get("status", "")).upper() == "COMPLETED")
        per_agent_stats.append(
            {
                "agentName": agent_name,
                "totalRuns": len(items),
                "successRate": round(succ / len(items), 4) if items else 1.0,
                "p50LatencyMs": _percentile(lats, 50),
                "p95LatencyMs": _percentile(lats, 95),
                "lastRunAt": items[0].get("completedAt") or items[0].get("created_at"),
            }
        )

    return {
        "status": "ACTIVE",
        "registeredAgents": [
            "INSPECTION_TRIAGE_AGENT",
            "COMPLIANCE_GUARDRAIL_AGENT",
            "MONSOON_BUDGET_AGENT",
            "ECOSYSTEM_INTAKE_AGENT",
            "SECURITY_SENTINEL_AGENT",
        ],
        "totalRuns": total_runs,
        "overallSuccessRate": round(completed / total_runs, 4) if total_runs else 1.0,
        "p50LatencyMs": _percentile(all_latencies, 50),
        "p95LatencyMs": _percentile(all_latencies, 95),
        "agents": per_agent_stats,
    }
