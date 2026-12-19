"""Spatial Clearance Guardrail, PuLP Budget Optimizer, LangGraph Agents, Security & Model Registry Routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.agents.orchestrator import (
    run_monsoon_budget_agent,
    run_security_sentinel_agent,
)
from backend.analytics.budget_optimizer import optimize_budget_plan
from backend.analytics.clearance import run_postgis_spatial_clearance
from backend.db.repositories import (
    AssetRepository,
    GovernanceRepository,
    TenantRepository,
)
from backend.db.session import tenant_session_scope
from backend.logging_config import ProblemException
from backend.ml_training.manifest import ModelManifestStore
from backend.ml_training.train_monsoon_risk import summarize_weather_features
from backend.security.audit import AuditRowSnapshot, append_audit_log
from backend.security.tenant import (
    AuthenticatedPrincipal,
    UserRole,
    enforce_block_scope,
    get_current_principal,
    require_roles,
)
from backend.services.weather_sync import WeatherObservationRow

router = APIRouter(tags=["governance"])


class ClearanceRequest(BaseModel):
    assetUid: str = Field(min_length=2, max_length=96)
    proposedScheme: str = Field(min_length=2, max_length=48)


class OptimizeBudgetRequest(BaseModel):
    budgetLakhs: float = Field(gt=0.0, le=100000.0)
    blockCode: str | None = Field(default=None)
    assetUids: list[str] | None = Field(default=None)


class MonsoonAgentRequest(BaseModel):
    budgetLakhs: float = Field(gt=0.0, le=100000.0)
    blockCode: str | None = Field(default=None)
    lang: str = Field(default="ta")


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (fwd or (request.client.host if request.client else ""))[:64]


async def _load_tenant_weather_summary(session: Any, tenant_id: str) -> dict[str, float]:
    rows = (
        await session.execute(
            text(
                """
                SELECT obs_date, source, precipitation_mm, temp_max_c, temp_min_c, wind_max_kmh
                FROM weather_observations
                WHERE tenant_id = :tenant_id
                ORDER BY obs_date ASC
                """
            ),
            {"tenant_id": tenant_id},
        )
    ).mappings().all()
    obs = [
        WeatherObservationRow(
            obs_date=r["obs_date"],
            source=str(r["source"]),
            precipitation_mm=float(r["precipitation_mm"] or 0.0),
            temp_max_c=float(r["temp_max_c"]) if r["temp_max_c"] is not None else None,
            temp_min_c=float(r["temp_min_c"]) if r["temp_min_c"] is not None else None,
            wind_max_kmh=float(r["wind_max_kmh"]) if r["wind_max_kmh"] is not None else None,
        )
        for r in rows
    ]
    return summarize_weather_features(obs)


@router.post("/api/v1/guardrail/check-clearance")
async def check_spatial_clearance(
    payload: ClearanceRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    async with tenant_session_scope(principal.tenantId) as session:
        asset = await AssetRepository(session).get_asset_by_uid(principal.tenantId, payload.assetUid)
        if not asset:
            raise ProblemException(
                status=404,
                title="Asset Not Found",
                detail=f"Asset '{payload.assetUid}' not found.",
                code="ASSET_NOT_FOUND",
            )
        enforce_block_scope(principal, asset["blockCode"])

        verdict = await run_postgis_spatial_clearance(
            session,
            tenant_id=principal.tenantId,
            asset_uid=payload.assetUid,
            proposed_scheme=payload.proposedScheme,
        )
        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="CHECK_SPATIAL_CLEARANCE",
            entity_type="ASSET",
            entity_id=payload.assetUid,
            metadata={
                "scheme": payload.proposedScheme,
                "status": verdict["status"],
                "savings_lakhs": verdict["potentialSavingsLakhs"],
            },
            ip_address=_client_ip(request),
        )
        return verdict


@router.post("/api/v1/analytics/optimize-budget")
async def optimize_budget(
    payload: OptimizeBudgetRequest,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    effective_block = payload.blockCode
    if principal.role == UserRole.BLOCK_ENGINEER and principal.assignedBlockCode:
        if effective_block and effective_block.upper() != "ALL":
            enforce_block_scope(principal, effective_block)
        effective_block = principal.assignedBlockCode

    async with tenant_session_scope(principal.tenantId) as session:
        policy = await TenantRepository(session).get_scoring_policy(principal.tenantId)
        if not policy:
            raise ProblemException(
                status=503,
                title="Scoring Policy Missing",
                detail="Tenant scoring policy is not bootstrapped.",
                code="POLICY_NOT_CONFIGURED",
            )
        assets = await AssetRepository(session).list_assets(
            principal.tenantId, block_code=effective_block
        )
        if payload.assetUids:
            allowed_uids = set(payload.assetUids)
            assets = [a for a in assets if a["uid"] in allowed_uids]

        return optimize_budget_plan(
            assets=assets,
            budget_lakhs=payload.budgetLakhs,
            pulp_weights=dict(policy["pulp_weights_json"]),
            block_equity_cap_ratio=float(policy["block_equity_cap_ratio"]),
        )


@router.post("/api/v1/agents/plan-monsoon-budget")
async def trigger_monsoon_budget_agent(
    payload: MonsoonAgentRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    effective_block = payload.blockCode
    if principal.role == UserRole.BLOCK_ENGINEER and principal.assignedBlockCode:
        if effective_block and effective_block.upper() != "ALL":
            enforce_block_scope(principal, effective_block)
        effective_block = principal.assignedBlockCode

    async with tenant_session_scope(principal.tenantId) as session:
        t_repo = TenantRepository(session)
        boot = await t_repo.get_bootstrap_config(principal.tenantId)
        policy = await t_repo.get_scoring_policy(principal.tenantId)
        if not boot or not policy:
            raise ProblemException(
                status=503,
                title="Tenant Not Bootstrapped",
                detail="Tenant metadata or scoring policy is missing.",
                code="TENANT_INCOMPLETE",
            )
        assets = await AssetRepository(session).list_assets(
            principal.tenantId, block_code=effective_block
        )
        weather_summary = await _load_tenant_weather_summary(session, principal.tenantId)

        run = run_monsoon_budget_agent(
            tenant_id=principal.tenantId,
            district_name_ta=boot["districtNameTa"],
            district_name_en=boot["districtNameEn"],
            initiated_by=principal.email,
            budget_cap_lakhs=payload.budgetLakhs,
            assets=assets,
            weather_summary=weather_summary,
            policy=policy,
        )

        await session.execute(
            text(
                """
                INSERT INTO agent_runs (
                    run_id, tenant_id, agent_name, trigger_source, initiated_by,
                    input_summary_json, tool_trace_json, output_json,
                    summary_ta, summary_en, budget_cap_lakhs, status,
                    latency_ms, started_at, completed_at
                )
                VALUES (
                    CAST(:run_id AS uuid), :tenant_id, :agent_name, 'API_USER', :initiated_by,
                    CAST(:input_json AS jsonb), CAST(:trace_json AS jsonb), CAST(:output_json AS jsonb),
                    :summary_ta, :summary_en, :budget_cap_lakhs, :status,
                    :latency_ms, :started_at, :completed_at
                )
                """
            ),
            {
                "run_id": run["id"],
                "tenant_id": principal.tenantId,
                "agent_name": run["agentName"],
                "initiated_by": principal.email,
                "input_json": json.dumps(
                    {"budgetLakhs": payload.budgetLakhs, "blockCode": effective_block}
                ),
                "trace_json": json.dumps(run["toolTraces"], ensure_ascii=False),
                "output_json": json.dumps(run.get("output") or {}, ensure_ascii=False),
                "summary_ta": run["summaryTa"],
                "summary_en": run["summaryEn"],
                "budget_cap_lakhs": run["budgetCapLakhs"],
                "status": run["status"],
                "latency_ms": run["latencyMs"],
                "started_at": datetime.fromisoformat(run["startedAt"]),
                "completed_at": datetime.fromisoformat(run["completedAt"]),
            },
        )

        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="RUN_MONSOON_BUDGET_AGENT",
            entity_type="AGENT_RUN",
            entity_id=run["id"],
            metadata={"budget_lakhs": payload.budgetLakhs, "latency_ms": run["latencyMs"]},
            ip_address=_client_ip(request),
        )
        return {k: v for k, v in run.items() if k != "output"}


@router.post("/api/v1/agents/run-security-sentinel")
async def trigger_security_sentinel_agent(
    principal: AuthenticatedPrincipal = Depends(require_roles(UserRole.DRDA_ADMIN)),
) -> dict[str, Any]:
    async with tenant_session_scope(principal.tenantId) as session:
        t_repo = TenantRepository(session)
        boot = await t_repo.get_bootstrap_config(principal.tenantId)
        policy = await t_repo.get_scoring_policy(principal.tenantId)
        if not boot or not policy:
            raise ProblemException(
                status=503,
                title="Tenant Not Bootstrapped",
                detail="Tenant metadata or scoring policy is missing.",
                code="TENANT_INCOMPLETE",
            )

        insp_rows = (
            await session.execute(
                text(
                    """
                    SELECT
                        i.asset_uid, i.captured_at, i.gps_lat, i.gps_lon,
                        i.gps_accuracy_m, i.photo_phash, u.email AS actor_email,
                        ST_X(ST_Centroid(a.geom)) AS asset_centroid_lon,
                        ST_Y(ST_Centroid(a.geom)) AS asset_centroid_lat
                    FROM inspections_log i
                    JOIN assets_master a ON a.asset_uid = i.asset_uid AND a.tenant_id = i.tenant_id
                    LEFT JOIN users u ON u.user_id = i.inspector_id
                    WHERE i.tenant_id = :tenant_id
                    ORDER BY i.captured_at DESC
                    LIMIT 250
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        audit_rows = (
            await session.execute(
                text(
                    """
                    SELECT log_id, tenant_id, actor_user_id, action, entity_id,
                           metadata_json, prev_hash, row_hash, created_at
                    FROM audit_logs
                    WHERE tenant_id = :tenant_id
                    ORDER BY log_id ASC
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        snapshots = [
            AuditRowSnapshot(
                log_id=int(r["log_id"]),
                tenant_id=str(r["tenant_id"]),
                actor_user_id=str(r["actor_user_id"]),
                action=str(r["action"]),
                entity_id=str(r["entity_id"]),
                metadata_json=dict(r["metadata_json"] or {}),
                prev_hash=str(r["prev_hash"]),
                row_hash=str(r["row_hash"]),
                created_at=r["created_at"],
            )
            for r in audit_rows
        ]

        run = run_security_sentinel_agent(
            tenant_id=principal.tenantId,
            district_name_ta=boot["districtNameTa"],
            district_name_en=boot["districtNameEn"],
            initiated_by=principal.email,
            inspections=[dict(r) for r in insp_rows],
            audit_rows=snapshots,
            policy=policy,
        )

        await session.execute(
            text(
                """
                INSERT INTO agent_runs (
                    run_id, tenant_id, agent_name, trigger_source, initiated_by,
                    input_summary_json, tool_trace_json, output_json,
                    summary_ta, summary_en, status, latency_ms, started_at, completed_at
                )
                VALUES (
                    CAST(:run_id AS uuid), :tenant_id, :agent_name, 'API_USER', :initiated_by,
                    CAST(:input_json AS jsonb), CAST(:trace_json AS jsonb), CAST(:output_json AS jsonb),
                    :summary_ta, :summary_en, :status, :latency_ms, :started_at, :completed_at
                )
                """
            ),
            {
                "run_id": run["id"],
                "tenant_id": principal.tenantId,
                "agent_name": run["agentName"],
                "initiated_by": principal.email,
                "input_json": json.dumps({"inspections_scanned": len(insp_rows)}),
                "trace_json": json.dumps(run["toolTraces"], ensure_ascii=False),
                "output_json": json.dumps(run.get("output") or {}, ensure_ascii=False),
                "summary_ta": run["summaryTa"],
                "summary_en": run["summaryEn"],
                "status": run["status"],
                "latency_ms": run["latencyMs"],
                "started_at": datetime.fromisoformat(run["startedAt"]),
                "completed_at": datetime.fromisoformat(run["completedAt"]),
            },
        )
        return {k: v for k, v in run.items() if k != "output"}


@router.get("/api/v1/agents/runs")
async def list_agent_runs(
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> list[dict[str, Any]]:
    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT
                        run_id, agent_name, status, initiated_by, started_at,
                        completed_at, latency_ms, budget_cap_lakhs,
                        summary_ta, summary_en, tool_trace_json
                    FROM agent_runs
                    WHERE tenant_id = :tenant_id
                    ORDER BY started_at DESC
                    LIMIT 50
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        return [
            {
                "id": str(r["run_id"]),
                "agentName": str(r["agent_name"]),
                "status": str(r["status"]),
                "initiatedBy": str(r["initiated_by"]),
                "startedAt": r["started_at"].isoformat(),
                "completedAt": r["completed_at"].isoformat() if r["completed_at"] else None,
                "latencyMs": int(r["latency_ms"] or 0),
                "budgetCapLakhs": float(r["budget_cap_lakhs"]) if r["budget_cap_lakhs"] is not None else None,
                "summaryTa": str(r["summary_ta"]),
                "summaryEn": str(r["summary_en"]),
                "toolTraces": list(r["tool_trace_json"] or []),
            }
            for r in rows
        ]


@router.get("/api/v1/security/threats")
async def list_security_threats(
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> list[dict[str, Any]]:
    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT
                        event_id, event_type, severity, actor_email, asset_uid,
                        anomaly_score, details_ta, details_en, blocked, detected_at
                    FROM security_events
                    WHERE tenant_id = :tenant_id
                    ORDER BY detected_at DESC
                    LIMIT 100
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        # Normalize DB severity/eventType cleanly to frontend SecurityThreatEvent contract
        allowed_types = {
            "PHASH_REPLAY",
            "GPS_TELEPORT",
            "ISOLATION_FOREST_ANOMALY",
            "BLOCK_SCOPE_DENIED",
            "RATE_LIMIT",
        }
        return [
            {
                "id": str(r["event_id"]),
                "eventType": (
                    str(r["event_type"])
                    if str(r["event_type"]) in allowed_types
                    else "ISOLATION_FOREST_ANOMALY"
                ),
                "severity": "HIGH" if str(r["severity"]) == "CRITICAL" else str(r["severity"]),
                "actorEmail": r["actor_email"],
                "assetUid": r["asset_uid"],
                "anomalyScore": float(r["anomaly_score"]) if r["anomaly_score"] is not None else None,
                "detectedAt": r["detected_at"].isoformat(),
                "detailsTa": str(r["details_ta"]),
                "detailsEn": str(r["details_en"]),
                "blocked": bool(r["blocked"]),
            }
            for r in rows
        ]


@router.get("/api/v1/security/audit-chain/verify")
async def verify_audit_chain(
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    async with tenant_session_scope(principal.tenantId) as session:
        return await GovernanceRepository(session).verify_tenant_audit_chain(principal.tenantId)


@router.get("/api/v1/models/registry")
async def list_model_registry(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}

    # 1. Load live entries from PostgreSQL model_registry
    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT model_id, name, version, task, roc_auc, f1_score, status, trained_at
                    FROM model_registry
                    WHERE tenant_id IS NULL OR tenant_id = :tenant_id
                    ORDER BY trained_at DESC
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        for r in rows:
            entries[str(r["model_id"])] = {
                "modelId": str(r["model_id"]),
                "name": str(r["name"]),
                "version": str(r["version"]),
                "task": str(r["task"]),
                "rocAuc": round(float(r["roc_auc"] or 0.0), 4),
                "f1Score": round(float(r["f1_score"]), 4) if r["f1_score"] is not None else None,
                "trainedAt": r["trained_at"].isoformat(),
                "status": str(r["status"]),
            }

    # 2. Merge local trained manifest entries if not yet synced to DB
    manifest = ModelManifestStore().load()
    for m in (manifest.get("models") or {}).values():
        mid = str(m.get("model_id") or "")
        if not mid or mid in entries:
            continue
        metrics = m.get("metrics") or {}
        entries[mid] = {
            "modelId": mid,
            "name": str(m.get("name") or mid),
            "version": str(m.get("version") or "v1"),
            "task": str(m.get("task") or "ml"),
            "rocAuc": round(float(metrics.get("roc_auc") or metrics.get("mAP50") or 0.0), 4),
            "f1Score": (
                round(float(metrics["f1_score"]), 4)
                if metrics.get("f1_score") is not None
                else None
            ),
            "trainedAt": str(m.get("trained_at") or datetime.now(UTC).isoformat()),
            "status": str(m.get("status") or "ACTIVE"),
        }

    return list(entries.values())


@router.get("/api/v1/security/firewall/status")
async def get_firewall_status(
    _principal: AuthenticatedPrincipal = Depends(require_roles(UserRole.DRDA_ADMIN, UserRole.SAAS_SUPER_ADMIN)),
) -> dict[str, Any]:
    from backend.security.firewall import get_waf_stats

    return get_waf_stats()


@router.get("/api/v1/security/blockchain/status")
async def get_blockchain_status(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    from backend.config import get_settings
    from backend.security.audit import verify_audit_chain_rows as verify_audit_chain
    from backend.security.blockchain import build_blockchain_anchor_summary

    settings = get_settings()
    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT log_id, tenant_id, actor_user_id, action, entity_id,
                           metadata_json, prev_hash, row_hash, created_at
                    FROM audit_logs
                    WHERE tenant_id = :tenant_id
                    ORDER BY log_id ASC
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

        snapshots = [
            AuditRowSnapshot(
                log_id=int(r["log_id"]),
                tenant_id=str(r["tenant_id"]),
                actor_user_id=str(r["actor_user_id"]),
                action=str(r["action"]),
                entity_id=str(r["entity_id"]),
                metadata_json=dict(r["metadata_json"] or {}),
                prev_hash=str(r["prev_hash"]),
                row_hash=str(r["row_hash"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]
        verification = verify_audit_chain(snapshots)
        return build_blockchain_anchor_summary(
            tenant_id=principal.tenantId,
            audit_rows=[dict(r) for r in rows],
            chain_valid=bool(verification["valid"]),
            private_key_pem=settings.JWT_PRIVATE_KEY_PEM,
        )


@router.get("/api/v1/security/blockchain/proof/{log_id}")
async def get_blockchain_merkle_proof(
    log_id: int,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    from backend.security.blockchain import (
        build_merkle_inclusion_proof,
        compute_merkle_root,
        verify_merkle_inclusion_proof,
    )

    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT log_id, row_hash, action, entity_id, created_at
                    FROM audit_logs
                    WHERE tenant_id = :tenant_id
                    ORDER BY log_id ASC
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

    leaf_hashes = [str(r["row_hash"]) for r in rows]
    target_idx = next((i for i, r in enumerate(rows) if int(r["log_id"]) == log_id), -1)
    if target_idx < 0:
        raise ProblemException(
            status=404,
            title="Audit Block Not Found",
            detail=f"Audit log_id={log_id} was not found in tenant blockchain.",
            code="BLOCK_NOT_FOUND",
        )

    merkle_root = compute_merkle_root(leaf_hashes)
    proof = build_merkle_inclusion_proof(leaf_hashes, target_idx)
    leaf_hash = leaf_hashes[target_idx]
    return {
        "logId": log_id,
        "leafIndex": target_idx,
        "leafHash": leaf_hash,
        "merkleRoot": merkle_root,
        "proofPath": proof,
        "verified": verify_merkle_inclusion_proof(leaf_hash, proof, merkle_root),
    }


@router.get("/api/v1/agents/metrics")
async def get_agentops_metrics(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    from backend.agents.agentops import summarize_agentops_metrics

    async with tenant_session_scope(principal.tenantId) as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT agent_name, status, latency_ms, completed_at, started_at AS created_at
                    FROM agent_runs
                    WHERE tenant_id = :tenant_id
                    ORDER BY started_at DESC
                    LIMIT 200
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).mappings().all()

    return summarize_agentops_metrics([dict(r) for r in rows])


class MlopsIngestPayload(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/api/v1/mlops/ingest-and-retrain")
async def trigger_mlops_ingest_and_retrain(
    payload: MlopsIngestPayload,
    principal: AuthenticatedPrincipal = Depends(require_roles(UserRole.DRDA_ADMIN, UserRole.SAAS_SUPER_ADMIN)),
) -> dict[str, Any]:
    import asyncio
    from pathlib import Path

    from backend.ml_training.mlops_pipeline import run_continuous_mlops_pipeline

    cfg_map = {"tn-kkh": Path("backend/config/tenants/kanniyakumari.json")}
    cfg_path = cfg_map.get(principal.tenantId, Path("backend/config/tenants/kanniyakumari.json"))
    return await asyncio.to_thread(
        run_continuous_mlops_pipeline,
        tenant_cfg_path=cfg_path,
        incoming_records=payload.records,
    )


class PanchayatTxRequest(BaseModel):
    txType: str = Field(pattern="^(EXPENDITURE|INSPECTION|CONTRACTOR_WORK|SANCTION)$")
    assetUid: str = Field(min_length=3, max_length=120)
    blockCode: str = Field(min_length=2, max_length=40)
    panchayatCode: str = Field(min_length=2, max_length=60)
    amountInr: float = Field(ge=0.0)
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/api/v1/security/panchayat-chain/status")
async def get_panchayat_chain_status(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    from backend.security.panchayat_chain import get_panchayat_network

    return get_panchayat_network(principal.tenantId).verify_network_consensus()


@router.post("/api/v1/security/panchayat-chain/commit")
async def commit_panchayat_chain_tx(
    req_body: PanchayatTxRequest,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER, UserRole.SAAS_SUPER_ADMIN)
    ),
) -> dict[str, Any]:
    from backend.security.panchayat_chain import get_panchayat_network

    net = get_panchayat_network(principal.tenantId)
    tx = net.create_panchayat_tx(
        tx_type=req_body.txType,
        asset_uid=req_body.assetUid,
        block_code=req_body.blockCode,
        panchayat_code=req_body.panchayatCode,
        amount_inr=req_body.amountInr,
        payload=req_body.payload,
    )
    block = net.sync_and_commit_pbft_block()
    return {
        "txId": tx.tx_id,
        "blockIndex": block.index if block else None,
        "blockHash": block.block_hash if block else None,
        "merkleRoot": block.merkle_root if block else None,
        "pbftVotes": len(block.pbft_votes) if block else 0,
    }


@router.get("/api/v1/public/blockchain/verify/{tx_id}")
async def verify_public_blockchain_tx(tx_id: str, tenant_id: str = "tn-kkh") -> dict[str, Any]:
    """Login-free public verification of approved governance audit proofs (zero citizen PII)."""
    from backend.security.panchayat_chain import get_panchayat_network

    proof = get_panchayat_network(tenant_id).get_public_audit_proof(tx_id)
    if proof is None:
        raise ProblemException(
            status=404,
            title="Audit Proof Not Found",
            detail=f"Transaction '{tx_id}' was not found in the governance ledger.",
            code="TX_NOT_FOUND",
        )
    return proof


class GemmaAnalyzePayload(BaseModel):
    prompt: str = Field(min_length=3, max_length=2000)
    systemPrompt: str | None = Field(default=None, max_length=500)
    maxNewTokens: int = Field(default=256, ge=16, le=1024)


@router.get("/api/v1/ai/gemma/status")
async def get_local_gemma_status(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    from backend.ai.gemma_engine import get_local_gemma_engine

    return get_local_gemma_engine().status()


@router.post("/api/v1/ai/gemma/analyze")
async def run_local_gemma_analysis(
    payload: GemmaAnalyzePayload,
    _principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER, UserRole.SAAS_SUPER_ADMIN)
    ),
) -> dict[str, Any]:
    import asyncio

    from backend.ai.gemma_engine import get_local_gemma_engine

    engine = get_local_gemma_engine()
    return await asyncio.to_thread(
        engine.generate_text,
        payload.prompt,
        system_prompt=payload.systemPrompt
        or "You are a concise, factual GovTech AI assistant for DRDA Kanniyakumari.",
        max_new_tokens=payload.maxNewTokens,
    )

