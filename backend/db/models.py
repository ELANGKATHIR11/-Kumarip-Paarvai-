"""SQLAlchemy 2.0 async ORM models mirroring backend/db/schema.sql."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    district_name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    district_name_ta: Mapped[str] = mapped_column(String(200), nullable=False)
    govt_banner_en: Mapped[str] = mapped_column(String(240), nullable=False)
    govt_banner_ta: Mapped[str] = mapped_column(String(300), nullable=False)
    state_code: Mapped[str] = mapped_column(String(16), nullable=False)
    lgd_district_code: Mapped[str] = mapped_column(String(32), nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(48), nullable=False, default="STATE_ENTERPRISE")
    bbox_geom: Mapped[Any] = mapped_column(Geometry(geometry_type="POLYGON", srid=4326), nullable=False)
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    default_zoom: Mapped[float] = mapped_column(Float, nullable=False, default=10.5)
    snapshot_years_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TenantScoringPolicy(Base):
    __tablename__ = "tenant_scoring_policies"

    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), primary_key=True
    )
    aci_bands_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    defect_severity_weights_json: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    spatial_buffer_meters: Mapped[float] = mapped_column(Float, nullable=False, default=25.0)
    duplicate_lookback_months: Mapped[int] = mapped_column(Integer, nullable=False, default=36)
    default_geofence_meters: Mapped[float] = mapped_column(Float, nullable=False, default=150.0)
    max_travel_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=120.0)
    phash_hamming_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    isolation_forest_contamination: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    pulp_weights_json: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    block_equity_cap_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.45)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReferenceScheme(Base):
    __tablename__ = "reference_schemes"

    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), primary_key=True
    )
    scheme_code: Mapped[str] = mapped_column(String(48), primary_key=True)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ta: Mapped[str] = mapped_column(String(240), nullable=False)
    default_dlp_years: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    funding_source: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),)

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    assigned_block_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_vp_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    token_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LgdHierarchy(Base):
    __tablename__ = "lgd_hierarchy"

    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), primary_key=True
    )
    lgd_code: Mapped[str] = mapped_column(String(48), primary_key=True)
    level: Mapped[str] = mapped_column(String(24), nullable=False)
    code_short: Mapped[str] = mapped_column(String(64), nullable=False)
    name_en: Mapped[str] = mapped_column(String(180), nullable=False)
    name_ta: Mapped[str] = mapped_column(String(220), nullable=False)
    parent_lgd_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    population: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    coastal_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_zoom: Mapped[float] = mapped_column(Float, nullable=False, default=12.0)
    geom: Mapped[Any | None] = mapped_column(Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True)


class AssetMaster(Base):
    __tablename__ = "assets_master"

    asset_uid: Mapped[str] = mapped_column(String(96), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    vp_lgd_code: Mapped[str] = mapped_column(String(48), nullable=False)
    block_code: Mapped[str] = mapped_column(String(64), nullable=False)
    block_name_en: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    block_name_ta: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    panchayat_name_en: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    panchayat_name_ta: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    habitation_name_en: Mapped[str] = mapped_column(String(180), nullable=False, default="")
    habitation_name_ta: Mapped[str] = mapped_column(String(220), nullable=False, default="")
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    asset_name_en: Mapped[str] = mapped_column(String(240), nullable=False)
    asset_name_ta: Mapped[str] = mapped_column(String(280), nullable=False)
    geom: Mapped[Any] = mapped_column(Geometry(geometry_type="GEOMETRY", srid=4326), nullable=False)
    length_m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    area_sqm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    population_served: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    coastal_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    monsoon_runoff_zone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    estimated_repair_cost_inr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    qr_token: Mapped[str] = mapped_column(String(96), nullable=False, unique=True)
    photo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_aci: Mapped[float] = mapped_column(Float, nullable=False, default=65.0)
    verified_by_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    condition_band: Mapped[str] = mapped_column(String(16), nullable=False, default="FAIR")
    predicted_failure_prob: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rul_months: Mapped[float | None] = mapped_column(Float, nullable=True)
    shap_factors_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    aci_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    last_inspected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    imported_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data_provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="OFFICIAL")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkLedger(Base):
    __tablename__ = "works_ledger"

    work_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    asset_uid: Mapped[str] = mapped_column(
        String(96), ForeignKey("assets_master.asset_uid", ondelete="CASCADE"), nullable=False
    )
    scheme_code: Mapped[str] = mapped_column(String(48), nullable=False)
    work_year: Mapped[int] = mapped_column(Integer, nullable=False)
    work_description_en: Mapped[str] = mapped_column(String(280), nullable=False)
    work_description_ta: Mapped[str] = mapped_column(String(320), nullable=False)
    sanctioned_cost_inr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    expenditure_inr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    contractor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    contractor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    dlp_years: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completion_date: Mapped[date] = mapped_column(Date, nullable=False)
    dlp_expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    bill_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PAID")
    work_geom: Mapped[Any | None] = mapped_column(Geometry(geometry_type="GEOMETRY", srid=4326), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InspectionLog(Base):
    __tablename__ = "inspections_log"

    inspection_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    asset_uid: Mapped[str] = mapped_column(
        String(96), ForeignKey("assets_master.asset_uid", ondelete="CASCADE"), nullable=False
    )
    inspector_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    geofence_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    photo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    photo_phash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    tamil_transcript: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extracted_voice_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    ai_defects_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    ai_suggested_aci: Mapped[float | None] = mapped_column(Float, nullable=True)
    cv_model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    verified_aci: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    security_risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="AI_DRAFT")


class CitizenReport(Base):
    __tablename__ = "citizen_reports"

    report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    asset_uid: Mapped[str] = mapped_column(
        String(96), ForeignKey("assets_master.asset_uid", ondelete="CASCADE"), nullable=False
    )
    reporter_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    photo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    tracking_code: Mapped[str] = mapped_column(String(48), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SUBMITTED")
    triaged_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    log_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentRunModel(Base):
    __tablename__ = "agent_runs"

    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    agent_name: Mapped[str] = mapped_column(String(96), nullable=False)
    trigger_source: Mapped[str] = mapped_column(String(64), nullable=False)
    initiated_by: Mapped[str] = mapped_column(String(160), nullable=False, default="system")
    input_summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    tool_trace_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    output_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    summary_ta: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    budget_cap_lakhs: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="COMPLETED")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SecurityEventModel(Base):
    __tablename__ = "security_events"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    asset_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    details_ta: Mapped[str] = mapped_column(Text, nullable=False, default="")
    details_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelRegistryModel(Base):
    __tablename__ = "model_registry"

    model_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    tenant_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    task: Mapped[str] = mapped_column(String(80), nullable=False)
    artifact_uri: Mapped[str] = mapped_column(Text, nullable=False)
    roc_auc: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    f1_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WeatherObservation(Base):
    __tablename__ = "weather_observations"

    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.tenant_id", ondelete="CASCADE"), primary_key=True
    )
    obs_date: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    precipitation_mm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    temp_max_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_min_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_max_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
