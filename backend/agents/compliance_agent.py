"""Spatial Duplicate & DLP Compliance Agent (LangGraph).

Wraps PostGIS/spatial overlap & active contractor DLP checks into a logged
LangGraph compliance workflow with bilingual justification and certificate ID.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict

from backend.agents.orchestrator import _execute_state_graph


class ComplianceAgentState(TypedDict, total=False):
    tenant_id: str
    initiated_by: str
    clearance_result: dict[str, Any]
    clearance_cert_id: str
    summary_ta: str
    summary_en: str
    tool_traces: list[dict[str, Any]]


def run_compliance_guardrail_agent(
    *,
    tenant_id: str,
    initiated_by: str,
    clearance_result: dict[str, Any],
) -> dict[str, Any]:
    """Run the Spatial Duplicate & DLP Compliance LangGraph DAG."""
    t_start = time.perf_counter()
    started_dt = datetime.now(UTC)

    def node_issue_certificate(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        res = state["clearance_result"]
        verdict = str(res.get("verdict") or "GREEN_CLEARED")
        cert_id = f"CLR-{tenant_id.upper()}-{uuid.uuid4().hex[:8].upper()}"

        summary_en = (
            f"Spatial & DLP compliance verdict: {verdict} (cert={cert_id}). "
            f"{res.get('reasonEn', '')}".strip()
        )
        summary_ta = (
            f"இடஞ்சார் & DLP இணக்க முடிவு: {verdict} (சான்று={cert_id}). "
            f"{res.get('reasonTa', '')}".strip()
        )
        traces.append(
            {
                "toolName": "spatial_dlp_compliance_certifier",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"verdict={verdict}",
                "outputSummary": f"cert_id={cert_id}",
            }
        )
        return {
            "clearance_cert_id": cert_id,
            "summary_en": summary_en,
            "summary_ta": summary_ta,
            "tool_traces": traces,
        }

    initial: ComplianceAgentState = {
        "tenant_id": tenant_id,
        "initiated_by": initiated_by,
        "clearance_result": clearance_result,
        "tool_traces": [],
    }
    final_state, graph_engine = _execute_state_graph(
        dict(initial),
        [("issue_certificate", node_issue_certificate)],
        state_schema=ComplianceAgentState,
    )

    completed_dt = datetime.now(UTC)
    total_ms = max(1, round((time.perf_counter() - t_start) * 1000))
    return {
        "id": str(uuid.uuid4()),
        "agentName": "COMPLIANCE_GUARDRAIL_AGENT",
        "tenantId": tenant_id,
        "startedAt": started_dt.isoformat(),
        "completedAt": completed_dt.isoformat(),
        "durationMs": total_ms,
        "status": "COMPLETED",
        "graphEngine": graph_engine,
        "initiatedBy": initiated_by,
        "summaryTa": final_state["summary_ta"],
        "summaryEn": final_state["summary_en"],
        "toolTraces": final_state["tool_traces"],
        "output": {
            "clearanceCertId": final_state["clearance_cert_id"],
            "clearance": clearance_result,
        },
    }
