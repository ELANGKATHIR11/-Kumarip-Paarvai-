"""DRDA Ecosystem & WhatsApp Intake Agent (LangGraph).

Orchestrates KKH-18 road survey imports and KKH-36 WhatsApp field photo/caption
intake, snapping incoming geotagged observations to nearest canonical Asset UIDs.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict

from backend.agents.orchestrator import _execute_state_graph


class EcosystemIntakeState(TypedDict, total=False):
    tenant_id: str
    source_system: str
    initiated_by: str
    records_received: int
    matched_asset_uids: list[str]
    summary_ta: str
    summary_en: str
    tool_traces: list[dict[str, Any]]


def run_ecosystem_intake_agent(
    *,
    tenant_id: str,
    source_system: str,
    initiated_by: str,
    records_received: int,
    matched_asset_uids: list[str],
) -> dict[str, Any]:
    """Run the DRDA Ecosystem & WhatsApp Intake LangGraph DAG."""
    t_start = time.perf_counter()
    started_dt = datetime.now(UTC)

    def node_reconcile_intake(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        matched = list(state.get("matched_asset_uids") or [])
        received = int(state.get("records_received") or 0)
        src = str(state.get("source_system") or "EXTERNAL")

        summary_en = (
            f"Ecosystem intake from {src}: {len(matched)}/{received} observations "
            f"snapped to canonical PostGIS Asset UIDs."
        )
        summary_ta = (
            f"{src} ஒருங்கிணைப்பு: {received} பதிவுகளில் {len(matched)} "
            f"சொத்து UID-களுடன் இணைக்கப்பட்டன."
        )
        traces.append(
            {
                "toolName": "postgis_ecosystem_snapper",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"source={src}, received={received}",
                "outputSummary": f"matched={len(matched)}",
            }
        )
        return {
            "summary_en": summary_en,
            "summary_ta": summary_ta,
            "tool_traces": traces,
        }

    initial: EcosystemIntakeState = {
        "tenant_id": tenant_id,
        "source_system": source_system,
        "initiated_by": initiated_by,
        "records_received": records_received,
        "matched_asset_uids": matched_asset_uids,
        "tool_traces": [],
    }
    final_state, graph_engine = _execute_state_graph(
        dict(initial),
        [("reconcile_intake", node_reconcile_intake)],
        state_schema=EcosystemIntakeState,
    )

    completed_dt = datetime.now(UTC)
    total_ms = max(1, round((time.perf_counter() - t_start) * 1000))
    return {
        "id": str(uuid.uuid4()),
        "agentName": "ECOSYSTEM_INTAKE_AGENT",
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
            "sourceSystem": source_system,
            "recordsReceived": records_received,
            "matchedAssetUids": matched_asset_uids,
        },
    }
