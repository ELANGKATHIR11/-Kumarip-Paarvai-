"""Stateful Multi-Agent Orchestration powered by LangGraph (StateGraph).

Implements two production governance agents:
  1. `MONSOON_BUDGET_AGENT`: Weather & Asset Load -> ONNX Monsoon Risk -> DLP Filter &
     PuLP 0-1 MILP Optimization -> Grounded Bilingual Executive Brief.
  2. `SECURITY_SENTINEL_AGENT`: Inspection Spoof & IsolationForest Scan -> Cryptographic
     Audit Chain Verification -> Bilingual Threat Brief.

Outputs verbatim `AgentRun` payloads matching `packages/shared-core/src/types/domain.ts`.
Zero hardcoded district names, coordinates, or fabricated LLM telemetry.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypedDict

from backend.ai.monsoon_engine import MonsoonRiskEngine
from backend.ai.sentinel_engine import SecuritySentinelEngine
from backend.analytics.budget_optimizer import optimize_budget_plan
from backend.security.audit import AuditRowSnapshot, verify_audit_chain_rows


class MonsoonAgentState(TypedDict, total=False):
    tenant_id: str
    district_name_ta: str
    district_name_en: str
    budget_cap_lakhs: float
    assets: list[dict[str, Any]]
    weather_summary: dict[str, float]
    policy: dict[str, Any]
    scored_assets: list[dict[str, Any]]
    model_status: str
    budget_plan: dict[str, Any]
    summary_ta: str
    summary_en: str
    tool_traces: list[dict[str, Any]]


class SentinelAgentState(TypedDict, total=False):
    tenant_id: str
    district_name_ta: str
    district_name_en: str
    inspections: list[dict[str, Any]]
    audit_rows: list[AuditRowSnapshot]
    policy: dict[str, Any]
    detected_threats: list[dict[str, Any]]
    audit_verification: dict[str, Any]
    summary_ta: str
    summary_en: str
    tool_traces: list[dict[str, Any]]


def _execute_state_graph(
    initial_state: dict[str, Any],
    nodes: list[tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]],
    state_schema: type[Any] = dict,
) -> tuple[dict[str, Any], str]:
    """Execute a typed linear DAG via real LangGraph `StateGraph` (with exact typed fallback)."""
    try:
        from langgraph.graph import END, StateGraph

        builder: Any = StateGraph(state_schema)
        for name, fn in nodes:
            builder.add_node(name, fn)
        builder.set_entry_point(nodes[0][0])
        for i in range(len(nodes) - 1):
            builder.add_edge(nodes[i][0], nodes[i + 1][0])
        builder.add_edge(nodes[-1][0], END)
        compiled = builder.compile()
        final_state = dict(compiled.invoke(initial_state))
        return final_state, "LANGGRAPH_STATEGRAPH"
    except ImportError:
        state = dict(initial_state)
        for _name, fn in nodes:
            update = fn(state)
            if isinstance(update, dict):
                state.update(update)
        return state, "TYPED_STATE_MACHINE_FALLBACK"


def _maybe_enrich_brief_with_gemini(
    *,
    fallback_ta: str,
    fallback_en: str,
    grounded_facts: dict[str, Any],
) -> tuple[str, str, str]:
    """Optionally polish grounded executive brief with Gemini when GEMINI_API_KEY is configured."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return fallback_ta, fallback_en, "DETERMINISTIC_GROUNDED"

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        prompt = (
            "You are a factual rural infrastructure governance summarizer. "
            "Using ONLY the verified JSON numbers below (do not invent any numbers, places, or assets), "
            "write a concise 2-sentence Tamil summary and 2-sentence English summary separated by '|||'.\n"
            f"VERIFIED_DATA={grounded_facts}"
        )
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        text_out = (getattr(resp, "text", None) or "").strip()
        if "|||" in text_out:
            ta_part, en_part = [p.strip() for p in text_out.split("|||", 1)]
            if ta_part and en_part:
                return ta_part, en_part, "GEMINI_2_5_FLASH_GROUNDED"
    except Exception:
        pass
    return fallback_ta, fallback_en, "DETERMINISTIC_GROUNDED"


def run_monsoon_budget_agent(
    *,
    tenant_id: str,
    district_name_ta: str,
    district_name_en: str,
    initiated_by: str,
    budget_cap_lakhs: float,
    assets: list[dict[str, Any]],
    weather_summary: dict[str, float],
    policy: dict[str, Any],
    monsoon_engine: MonsoonRiskEngine | None = None,
) -> dict[str, Any]:
    """Execute stateful Monsoon Preparedness & Budget Optimization Agent."""
    started_dt = datetime.now(UTC)
    t_start = time.perf_counter()
    engine = monsoon_engine or MonsoonRiskEngine()

    def node_load_context(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        rain_7d = float(state["weather_summary"].get("forecast_rain_7d_mm", 0.0))
        rain_30d = float(state["weather_summary"].get("rain_30d_mm", 0.0))
        traces.append(
            {
                "toolName": "load_weather_and_assets",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"tenant={state['tenant_id']}, budget={state['budget_cap_lakhs']}L",
                "outputSummary": f"assets={len(state['assets'])}, rain_30d={rain_30d:.1f}mm, forecast_7d={rain_7d:.1f}mm",
            }
        )
        return {"tool_traces": traces}

    def node_score_monsoon_risk(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        scored: list[dict[str, Any]] = []
        inferred_count = 0
        model_status = "MODEL_NOT_TRAINED"

        for asset in state["assets"]:
            pred = engine.predict_asset_risk(asset, state["weather_summary"])
            updated = dict(asset)
            if pred["status"] == "PREDICTED" and pred["predictedFailureProb"] is not None:
                updated["monsoonFailureRisk"] = pred["predictedFailureProb"]
                if pred["shapFactors"]:
                    updated["shapFactors"] = pred["shapFactors"]
                inferred_count += 1
                model_status = "PREDICTED"
            scored.append(updated)

        traces.append(
            {
                "toolName": "monsoon_onnx_risk_scorer",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"assets={len(state['assets'])}",
                "outputSummary": (
                    f"status={model_status}, scored={inferred_count}/{len(scored)}"
                    if model_status == "PREDICTED"
                    else "status=MODEL_NOT_TRAINED (used persisted asset risk fields)"
                ),
            }
        )
        return {"scored_assets": scored, "model_status": model_status, "tool_traces": traces}

    def node_optimize_budget(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        pol = state["policy"]
        plan = optimize_budget_plan(
            assets=state["scored_assets"],
            budget_lakhs=float(state["budget_cap_lakhs"]),
            pulp_weights=dict(pol.get("pulp_weights_json") or pol.get("pulp_weights") or {}),
            block_equity_cap_ratio=float(pol.get("block_equity_cap_ratio", 0.45)),
        )
        traces.append(
            {
                "toolName": "pulp_milp_budget_optimizer",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"cap={state['budget_cap_lakhs']}L, equity_cap={pol.get('block_equity_cap_ratio', 0.45)}",
                "outputSummary": (
                    f"solver={plan['solverEngine']}, selected={len(plan['selectedItems'])}, "
                    f"allocated={plan['allocatedLakhs']}L, dlp_skipped={len(plan['skippedDlpAssets'])}"
                ),
            }
        )
        return {"budget_plan": plan, "tool_traces": traces}

    def node_synthesize_brief(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        plan = state["budget_plan"]
        sel_cnt = len(plan["selectedItems"])
        dlp_cnt = len(plan["skippedDlpAssets"])
        alloc = plan["allocatedLakhs"]
        cap = plan["budgetLakhs"]
        citizens = plan["totalCitizensImpacted"]
        risk_pct = plan["totalRiskReductionPct"]
        rain_7d = float(state["weather_summary"].get("forecast_rain_7d_mm", 0.0))

        base_ta = (
            f"{state['district_name_ta']} மாவட்டத்திற்கு ₹{cap:.1f} லட்சம் வரம்பில் {sel_cnt} முன்னுரிமை சொத்துகளுக்கு "
            f"₹{alloc:.1f} லட்சம் ஒதுக்கீடு பரிந்துரைக்கப்பட்டது ({citizens:,} மக்கள் பயன்பெறுவர்; "
            f"{dlp_cnt} DLP உத்தரவாத சொத்துகள் பாதுகாப்பாகத் தவிர்க்கப்பட்டன; 7-நாள் மழை முன்னறிவிப்பு: {rain_7d:.1f} மி.மீ)."
        )
        base_en = (
            f"For {state['district_name_en']} within ₹{cap:.1f}L cap, selected {sel_cnt} priority assets "
            f"allocating ₹{alloc:.1f}L ({risk_pct:.1f}% risk reduction, {citizens:,} citizens impacted; "
            f"{dlp_cnt} active-DLP assets protected from duplicate sanction; 7-day forecast rain: {rain_7d:.1f} mm)."
        )

        summary_ta, summary_en, synth_mode = _maybe_enrich_brief_with_gemini(
            fallback_ta=base_ta,
            fallback_en=base_en,
            grounded_facts={
                "district": state["district_name_en"],
                "budget_lakhs": cap,
                "allocated_lakhs": alloc,
                "selected_count": sel_cnt,
                "dlp_skipped_count": dlp_cnt,
                "citizens_impacted": citizens,
                "risk_reduction_pct": risk_pct,
                "forecast_rain_7d_mm": rain_7d,
            },
        )
        traces.append(
            {
                "toolName": "bilingual_executive_synthesizer",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"selected={sel_cnt}, dlp_skipped={dlp_cnt}",
                "outputSummary": f"mode={synth_mode}",
            }
        )
        return {"summary_ta": summary_ta, "summary_en": summary_en, "tool_traces": traces}

    initial: MonsoonAgentState = {
        "tenant_id": tenant_id,
        "district_name_ta": district_name_ta,
        "district_name_en": district_name_en,
        "budget_cap_lakhs": budget_cap_lakhs,
        "assets": assets,
        "weather_summary": weather_summary,
        "policy": policy,
        "tool_traces": [],
    }
    final_state, graph_engine = _execute_state_graph(
        dict(initial),
        [
            ("load_context", node_load_context),
            ("score_risk", node_score_monsoon_risk),
            ("optimize_budget", node_optimize_budget),
            ("synthesize_brief", node_synthesize_brief),
        ],
        state_schema=MonsoonAgentState,
    )

    completed_dt = datetime.now(UTC)
    total_ms = max(1, round((time.perf_counter() - t_start) * 1000))

    return {
        "id": str(uuid.uuid4()),
        "agentName": "MONSOON_BUDGET_AGENT",
        "status": "COMPLETED",
        "initiatedBy": initiated_by,
        "startedAt": started_dt.isoformat(),
        "completedAt": completed_dt.isoformat(),
        "latencyMs": total_ms,
        "budgetCapLakhs": round(float(budget_cap_lakhs), 2),
        "summaryTa": final_state["summary_ta"],
        "summaryEn": final_state["summary_en"],
        "toolTraces": final_state["tool_traces"],
        "output": {
            "graphEngine": graph_engine,
            "modelStatus": final_state.get("model_status"),
            "budgetPlan": final_state["budget_plan"],
        },
    }


def run_security_sentinel_agent(
    *,
    tenant_id: str,
    district_name_ta: str,
    district_name_en: str,
    initiated_by: str,
    inspections: list[dict[str, Any]],
    audit_rows: list[AuditRowSnapshot],
    policy: dict[str, Any],
    sentinel_engine: SecuritySentinelEngine | None = None,
) -> dict[str, Any]:
    """Execute stateful AI Cyber & Fraud Sentinel Agent across recent inspections & audit ledger."""
    started_dt = datetime.now(UTC)
    t_start = time.perf_counter()
    engine = sentinel_engine or SecuritySentinelEngine()

    def node_scan_inspections(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        threats: list[dict[str, Any]] = []
        seen_phashes: list[tuple[str, str]] = []
        last_by_actor: dict[str, dict[str, Any]] = {}

        ordered = sorted(state["inspections"], key=lambda r: str(r.get("captured_at") or ""))
        ml_status = "MODEL_NOT_TRAINED"

        for rec in ordered:
            actor = str(rec.get("actor_email") or rec.get("inspector_id") or "field")
            captured_raw = rec.get("captured_at")
            captured_dt = (
                datetime.fromisoformat(str(captured_raw))
                if isinstance(captured_raw, str)
                else (captured_raw or datetime.now(UTC))
            )
            res = engine.evaluate_inspection(
                asset_uid=str(rec["asset_uid"]),
                actor_email=rec.get("actor_email"),
                captured_at=captured_dt,
                gps_lat=rec.get("gps_lat"),
                gps_lon=rec.get("gps_lon"),
                gps_accuracy_m=float(rec.get("gps_accuracy_m") or 8.0),
                asset_centroid_lon=float(rec.get("asset_centroid_lon") or rec.get("gps_lon") or 0.0),
                asset_centroid_lat=float(rec.get("asset_centroid_lat") or rec.get("gps_lat") or 0.0),
                photo_phash=rec.get("photo_phash"),
                historical_phashes=seen_phashes,
                previous_capture=last_by_actor.get(actor),
                policy=state["policy"],
                feature_vector=rec.get("feature_vector"),
            )
            ml_status = res["mlModelStatus"]
            threats.extend(res["threats"])
            if rec.get("photo_phash"):
                seen_phashes.append((str(rec["asset_uid"]), str(rec["photo_phash"])))
            last_by_actor[actor] = {
                "gps_lat": rec.get("gps_lat"),
                "gps_lon": rec.get("gps_lon"),
                "captured_at": captured_dt,
            }

        traces.append(
            {
                "toolName": "sentinel_inspection_scanner",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"inspections={len(ordered)}",
                "outputSummary": f"threats={len(threats)}, ml_status={ml_status}",
            }
        )
        return {"detected_threats": threats, "tool_traces": traces}

    def node_verify_audit(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        proof = verify_audit_chain_rows(state["audit_rows"])
        traces.append(
            {
                "toolName": "audit_hash_chain_verifier",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK" if proof["valid"] else "ERROR",
                "inputSummary": f"audit_blocks={len(state['audit_rows'])}",
                "outputSummary": f"valid={proof['valid']}, verified={proof['verifiedEntries']}",
            }
        )
        return {"audit_verification": proof, "tool_traces": traces}

    def node_compile_brief(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        traces = list(state.get("tool_traces") or [])
        threats = state["detected_threats"]
        proof = state["audit_verification"]
        high_cnt = sum(1 for t in threats if t["severity"] == "HIGH")
        chain_ta = "செல்லுபடியானது" if proof["valid"] else "முறிவு கண்டறியப்பட்டது"
        chain_en = "VALID" if proof["valid"] else "TAMPER_DETECTED"

        summary_ta = (
            f"{state['district_name_ta']} பாதுகாப்பு சோதனை முடிந்தது: {len(state['inspections'])} ஆய்வுகளில் "
            f"{len(threats)} அச்சுறுத்தல்கள் ({high_cnt} உயர் அபாயம்) கண்டறியப்பட்டன; "
            f"தணிக்கை சங்கிலி நிலை: {chain_ta} ({proof['verifiedEntries']} பதிவுகள்)."
        )
        summary_en = (
            f"{state['district_name_en']} security sweep completed: scanned {len(state['inspections'])} inspection(s), "
            f"flagged {len(threats)} threat event(s) ({high_cnt} HIGH severity); "
            f"cryptographic audit chain status: {chain_en} ({proof['verifiedEntries']} blocks)."
        )
        traces.append(
            {
                "toolName": "security_brief_synthesizer",
                "durationMs": max(1, round((time.perf_counter() - t0) * 1000)),
                "status": "OK",
                "inputSummary": f"threats={len(threats)}, audit_valid={proof['valid']}",
                "outputSummary": f"high_severity={high_cnt}",
            }
        )
        return {"summary_ta": summary_ta, "summary_en": summary_en, "tool_traces": traces}

    initial: SentinelAgentState = {
        "tenant_id": tenant_id,
        "district_name_ta": district_name_ta,
        "district_name_en": district_name_en,
        "inspections": inspections,
        "audit_rows": audit_rows,
        "policy": policy,
        "tool_traces": [],
    }
    final_state, graph_engine = _execute_state_graph(
        dict(initial),
        [
            ("scan_inspections", node_scan_inspections),
            ("verify_audit", node_verify_audit),
            ("compile_brief", node_compile_brief),
        ],
        state_schema=SentinelAgentState,
    )

    completed_dt = datetime.now(UTC)
    total_ms = max(1, round((time.perf_counter() - t_start) * 1000))

    return {
        "id": str(uuid.uuid4()),
        "agentName": "SECURITY_SENTINEL_AGENT",
        "status": "COMPLETED",
        "initiatedBy": initiated_by,
        "startedAt": started_dt.isoformat(),
        "completedAt": completed_dt.isoformat(),
        "latencyMs": total_ms,
        "budgetCapLakhs": None,
        "summaryTa": final_state["summary_ta"],
        "summaryEn": final_state["summary_en"],
        "toolTraces": final_state["tool_traces"],
        "output": {
            "graphEngine": graph_engine,
            "threats": final_state["detected_threats"],
            "auditVerification": final_state["audit_verification"],
        },
    }
