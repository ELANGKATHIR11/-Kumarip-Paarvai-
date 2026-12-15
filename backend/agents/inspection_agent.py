"""Inspection Vision & Voice Triage Agent (LangGraph).

Orchestrates media validation, CV defect ACI estimation, Tamil voice defect extraction,
and HITL AI_DRAFT governance escalation when ACI is critical or active DLP applies.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict

from backend.agents.orchestrator import _execute_state_graph


class InspectionTriageState(TypedDict, total=False):
    tenant_id: str
    asset_uid: str
    asset_type: str
    initiated_by: str
    photo_verified: bool
    ai_suggested_aci: float | None
    cv_defects: list[dict[str, Any]]
    voice_defects: list[str]
    dlp_active: bool
    policy: dict[str, Any]
    escalation_required: bool
    status: str
    summary_ta: str
    summary_en: str
    tool_traces: list[dict[str, Any]]


def run_inspection_triage_agent(
    *,
    tenant_id: str,
    asset_uid: str,
    asset_type: str,
    initiated_by: str,
    photo_verified: bool,
    ai_suggested_aci: float | None,
    cv_defects: list[dict[str, Any]],
    voice_defects: list[str],
    dlp_active: bool,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Run the stateful Inspection Vision & Voice Triage LangGraph DAG."""
    t_start = time.perf_counter()
    started_dt = datetime.now(UTC)

    def node_evaluate_evidence(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        traces.append(
            {
                "toolName": "validate_media_and_cv_voice",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"asset={state['asset_uid']}, type={state['asset_type']}",
                "outputSummary": (
                    f"photo_verified={state['photo_verified']}, "
                    f"cv_defects={len(state.get('cv_defects') or [])}, "
                    f"voice_defects={len(state.get('voice_defects') or [])}"
                ),
            }
        )
        return {"tool_traces": traces}

    def node_apply_hitl_governance(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        aci = state.get("ai_suggested_aci")
        bands = (state.get("policy") or {}).get("aci_bands") or {}
        critical_max = float(bands.get("critical_max", 40.0))
        is_critical = aci is not None and float(aci) < critical_max
        escalation = bool(is_critical or state.get("dlp_active"))
        status = "AI_DRAFT"

        summary_en = (
            f"Inspection triage for {state['asset_uid']} ({state['asset_type']}): "
            f"AI suggested ACI={aci if aci is not None else 'MANUAL_REVIEW'}, "
            f"status={status}, escalation={'REQUIRED' if escalation else 'STANDARD'}."
        )
        summary_ta = (
            f"{state['asset_uid']} ({state['asset_type']}) ஆய்வு பரிசீலனை: "
            f"AI பரிந்துரை ACI={aci if aci is not None else 'கைமுறை ஆய்வு'}, "
            f"நிலை={status}."
        )
        traces.append(
            {
                "toolName": "hitl_governance_router",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"aci={aci}, dlp_active={state.get('dlp_active')}",
                "outputSummary": f"status={status}, escalation={escalation}",
            }
        )
        return {
            "escalation_required": escalation,
            "status": status,
            "summary_en": summary_en,
            "summary_ta": summary_ta,
            "tool_traces": traces,
        }

    initial: InspectionTriageState = {
        "tenant_id": tenant_id,
        "asset_uid": asset_uid,
        "asset_type": asset_type,
        "initiated_by": initiated_by,
        "photo_verified": photo_verified,
        "ai_suggested_aci": ai_suggested_aci,
        "cv_defects": cv_defects,
        "voice_defects": voice_defects,
        "dlp_active": dlp_active,
        "policy": policy,
        "tool_traces": [],
    }
    final_state, graph_engine = _execute_state_graph(
        dict(initial),
        [
            ("evaluate_evidence", node_evaluate_evidence),
            ("apply_hitl_governance", node_apply_hitl_governance),
        ],
        state_schema=InspectionTriageState,
    )

    completed_dt = datetime.now(UTC)
    total_ms = max(1, round((time.perf_counter() - t_start) * 1000))
    return {
        "id": str(uuid.uuid4()),
        "agentName": "INSPECTION_TRIAGE_AGENT",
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
            "assetUid": asset_uid,
            "draftStatus": final_state["status"],
            "escalationRequired": final_state["escalation_required"],
            "aiSuggestedAci": ai_suggested_aci,
        },
    }
