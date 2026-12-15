-- =============================================================================
-- KKH-25 Panchayat Infrastructure Digital Twin — PostgreSQL 16 + PostGIS Schema
-- Zero hardcoded domain constants. Enforces native PostgreSQL Row-Level Security
-- (RLS) on every tenant-scoped table and cryptographic immutability on audit_logs.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- -----------------------------------------------------------------------------
-- 1. tenants (Multi-tenant district registry — dynamic metadata & map bounds)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tenants (
    tenant_id           VARCHAR(64) PRIMARY KEY,
    district_name_en    VARCHAR(160) NOT NULL,
    district_name_ta    VARCHAR(200) NOT NULL,
    govt_banner_en      VARCHAR(240) NOT NULL,
    govt_banner_ta      VARCHAR(300) NOT NULL,
    state_code          VARCHAR(16) NOT NULL,
    lgd_district_code   VARCHAR(32) NOT NULL,
    plan_tier           VARCHAR(48) NOT NULL DEFAULT 'STATE_ENTERPRISE',
    bbox_geom           geometry(Polygon, 4326) NOT NULL,
    centroid_lat        DOUBLE PRECISION NOT NULL,
    centroid_lon        DOUBLE PRECISION NOT NULL,
    default_zoom        DOUBLE PRECISION NOT NULL DEFAULT 10.5,
    snapshot_years_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tenants_bbox_gist ON tenants USING GIST (bbox_geom);
CREATE INDEX IF NOT EXISTS idx_tenants_active ON tenants (is_active);

-- -----------------------------------------------------------------------------
-- 2. tenant_scoring_policies (Dynamic ML, civil, DLP, security & PuLP weights)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tenant_scoring_policies (
    tenant_id                      VARCHAR(64) PRIMARY KEY REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    aci_bands_json                 JSONB NOT NULL,
    defect_severity_weights_json   JSONB NOT NULL,
    spatial_buffer_meters          DOUBLE PRECISION NOT NULL DEFAULT 25.0,
    duplicate_lookback_months      INTEGER NOT NULL DEFAULT 36,
    default_geofence_meters        DOUBLE PRECISION NOT NULL DEFAULT 150.0,
    max_travel_speed_kmh           DOUBLE PRECISION NOT NULL DEFAULT 120.0,
    phash_hamming_threshold        INTEGER NOT NULL DEFAULT 6,
    isolation_forest_contamination DOUBLE PRECISION NOT NULL DEFAULT 0.05,
    pulp_weights_json              JSONB NOT NULL,
    block_equity_cap_ratio         DOUBLE PRECISION NOT NULL DEFAULT 0.45,
    updated_at                     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 3. reference_schemes (Dynamic per-tenant RDPR funding schemes & DLP defaults)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reference_schemes (
    tenant_id         VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    scheme_code       VARCHAR(48) NOT NULL,
    name_en           VARCHAR(200) NOT NULL,
    name_ta           VARCHAR(240) NOT NULL,
    default_dlp_years INTEGER NOT NULL DEFAULT 3,
    funding_source    VARCHAR(80) NOT NULL,
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (tenant_id, scheme_code)
);

-- -----------------------------------------------------------------------------
-- 4. users (Argon2id credentials, 5-role RBAC, BOLA block/VP scope & lockout)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id             VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    full_name             VARCHAR(160) NOT NULL,
    email                 VARCHAR(255) NOT NULL,
    phone_hash            VARCHAR(64),
    password_hash         TEXT NOT NULL,
    role                  VARCHAR(32) NOT NULL CHECK (
                              role IN ('SAAS_SUPER_ADMIN', 'DRDA_ADMIN', 'BLOCK_ENGINEER', 'FIELD_STAFF', 'PUBLIC_CITIZEN')
                          ),
    assigned_block_code   VARCHAR(64),
    assigned_vp_code      VARCHAR(64),
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until          TIMESTAMPTZ,
    is_active             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, email)
);

CREATE INDEX IF NOT EXISTS idx_users_tenant_role ON users (tenant_id, role);
CREATE INDEX IF NOT EXISTS idx_users_tenant_block ON users (tenant_id, assigned_block_code);

-- -----------------------------------------------------------------------------
-- 5. refresh_tokens (SHA-256 hashed rotating tokens with family reuse revocation)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id  UUID NOT NULL,
    tenant_id  VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    user_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    ip_address VARCHAR(64),
    user_agent VARCHAR(300),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family ON refresh_tokens (family_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens (user_id, revoked_at);

-- -----------------------------------------------------------------------------
-- 6. lgd_hierarchy (Official Local Government Directory spatial hierarchy)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lgd_hierarchy (
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    lgd_code        VARCHAR(48) NOT NULL,
    level           VARCHAR(24) NOT NULL CHECK (level IN ('DISTRICT', 'BLOCK', 'VP', 'HABITATION')),
    code_short      VARCHAR(64) NOT NULL,
    name_en         VARCHAR(180) NOT NULL,
    name_ta         VARCHAR(220) NOT NULL,
    parent_lgd_code VARCHAR(48),
    population      INTEGER NOT NULL DEFAULT 0,
    coastal_flag    BOOLEAN NOT NULL DEFAULT FALSE,
    default_zoom    DOUBLE PRECISION NOT NULL DEFAULT 12.0,
    geom            geometry(MultiPolygon, 4326),
    PRIMARY KEY (tenant_id, lgd_code)
);

CREATE INDEX IF NOT EXISTS idx_lgd_hierarchy_geom_gist ON lgd_hierarchy USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_lgd_hierarchy_tenant_level ON lgd_hierarchy (tenant_id, level, code_short);

-- -----------------------------------------------------------------------------
-- 7. assets_master (PostGIS rural infrastructure digital twin registry)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS assets_master (
    asset_uid               VARCHAR(96) PRIMARY KEY,
    tenant_id               VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    vp_lgd_code             VARCHAR(48) NOT NULL,
    block_code              VARCHAR(64) NOT NULL,
    block_name_en           VARCHAR(160) NOT NULL DEFAULT '',
    block_name_ta           VARCHAR(200) NOT NULL DEFAULT '',
    panchayat_name_en       VARCHAR(160) NOT NULL DEFAULT '',
    panchayat_name_ta       VARCHAR(200) NOT NULL DEFAULT '',
    habitation_name_en      VARCHAR(180) NOT NULL DEFAULT '',
    habitation_name_ta      VARCHAR(220) NOT NULL DEFAULT '',
    asset_type              VARCHAR(32) NOT NULL CHECK (
                                asset_type IN ('road', 'oht', 'drain', 'building', 'pond', 'streetlight')
                            ),
    asset_name_en           VARCHAR(240) NOT NULL,
    asset_name_ta           VARCHAR(280) NOT NULL,
    geom                    geometry(Geometry, 4326) NOT NULL,
    length_m                DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    area_sqm                DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    population_served       INTEGER NOT NULL DEFAULT 0,
    coastal_distance_km     DOUBLE PRECISION,
    monsoon_runoff_zone     BOOLEAN NOT NULL DEFAULT FALSE,
    estimated_repair_cost_inr NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    qr_token                VARCHAR(96) NOT NULL UNIQUE,
    photo_url               TEXT,
    current_aci             DOUBLE PRECISION NOT NULL DEFAULT 65.0,
    verified_by_human       BOOLEAN NOT NULL DEFAULT FALSE,
    verified_note           TEXT,
    condition_band          VARCHAR(16) NOT NULL DEFAULT 'FAIR',
    predicted_failure_prob  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    rul_months              DOUBLE PRECISION,
    shap_factors_json       JSONB NOT NULL DEFAULT '[]'::jsonb,
    aci_history_json        JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_inspected_at       TIMESTAMPTZ,
    imported_from           VARCHAR(32),
    data_provenance         VARCHAR(32) NOT NULL DEFAULT 'OFFICIAL' CHECK (
                                data_provenance IN ('OFFICIAL', 'SAMPLE_INGESTED')
                            ),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_assets_geom_gist ON assets_master USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_assets_tenant_block_type ON assets_master (tenant_id, block_code, asset_type) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_assets_tenant_band ON assets_master (tenant_id, condition_band) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_assets_qr_token ON assets_master (qr_token);

-- -----------------------------------------------------------------------------
-- 8. works_ledger (Sanctioned RDPR works, expenditure, contractor & DLP expiry)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS works_ledger (
    work_id              VARCHAR(96) PRIMARY KEY,
    tenant_id            VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    asset_uid            VARCHAR(96) NOT NULL REFERENCES assets_master(asset_uid) ON DELETE CASCADE,
    scheme_code          VARCHAR(48) NOT NULL,
    work_year            INTEGER NOT NULL,
    work_description_en  VARCHAR(280) NOT NULL,
    work_description_ta  VARCHAR(320) NOT NULL,
    sanctioned_cost_inr  NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    expenditure_inr      NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    contractor_id        VARCHAR(64) NOT NULL,
    contractor_name      VARCHAR(200) NOT NULL,
    dlp_years            INTEGER NOT NULL DEFAULT 3,
    start_date           DATE,
    completion_date      DATE NOT NULL,
    dlp_expiry_date      DATE NOT NULL,
    bill_status          VARCHAR(32) NOT NULL DEFAULT 'PAID' CHECK (
                             bill_status IN ('PAID', 'FINAL_BILL_PENDING', 'PART_PAID')
                         ),
    work_geom            geometry(Geometry, 4326),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_works_geom_gist ON works_ledger USING GIST (work_geom);
CREATE INDEX IF NOT EXISTS idx_works_tenant_asset_dlp ON works_ledger (tenant_id, asset_uid, dlp_expiry_date DESC);
CREATE INDEX IF NOT EXISTS idx_works_tenant_contractor ON works_ledger (tenant_id, contractor_id);

-- -----------------------------------------------------------------------------
-- 9. inspections_log (Idempotent field capture, EXIF/pHash, AI draft & HITL)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS inspections_log (
    inspection_uuid       UUID PRIMARY KEY,
    tenant_id             VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    asset_uid             VARCHAR(96) NOT NULL REFERENCES assets_master(asset_uid) ON DELETE CASCADE,
    inspector_id          UUID REFERENCES users(user_id) ON DELETE SET NULL,
    captured_at           TIMESTAMPTZ NOT NULL,
    synced_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    gps_lat               DOUBLE PRECISION,
    gps_lon               DOUBLE PRECISION,
    gps_accuracy_m        DOUBLE PRECISION,
    geofence_verified     BOOLEAN NOT NULL DEFAULT FALSE,
    photo_url             TEXT,
    photo_sha256          VARCHAR(64),
    photo_phash           VARCHAR(32),
    audio_url             TEXT,
    tamil_transcript      TEXT NOT NULL DEFAULT '',
    extracted_voice_json  JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_defects_json       JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_suggested_aci      DOUBLE PRECISION,
    cv_model_version      VARCHAR(80),
    verified_aci          DOUBLE PRECISION,
    verified_by           UUID REFERENCES users(user_id) ON DELETE SET NULL,
    verified_at           TIMESTAMPTZ,
    security_risk_score   DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    status                VARCHAR(24) NOT NULL DEFAULT 'AI_DRAFT' CHECK (
                              status IN ('AI_DRAFT', 'VERIFIED', 'FLAGGED_SPOOF')
                          )
);

CREATE INDEX IF NOT EXISTS idx_inspections_tenant_asset ON inspections_log (tenant_id, asset_uid, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_inspections_tenant_phash ON inspections_log (tenant_id, photo_phash) WHERE photo_phash IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_inspections_inspector_time ON inspections_log (tenant_id, inspector_id, captured_at DESC);

-- -----------------------------------------------------------------------------
-- 10. citizen_reports (Public login-free QR grievance intake, DPDP phone hash)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS citizen_reports (
    report_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    asset_uid           VARCHAR(96) NOT NULL REFERENCES assets_master(asset_uid) ON DELETE CASCADE,
    reporter_phone_hash VARCHAR(64),
    category            VARCHAR(120) NOT NULL,
    description         TEXT NOT NULL,
    photo_url           TEXT,
    gps_lat             DOUBLE PRECISION,
    gps_lon             DOUBLE PRECISION,
    tracking_code       VARCHAR(48) NOT NULL UNIQUE,
    status              VARCHAR(32) NOT NULL DEFAULT 'SUBMITTED',
    triaged_by          UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_citizen_reports_tenant_asset ON citizen_reports (tenant_id, asset_uid, created_at DESC);

-- -----------------------------------------------------------------------------
-- 11. audit_logs (Cryptographically Hash-Chained Immutable Ledger)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    log_id        BIGSERIAL PRIMARY KEY,
    tenant_id     VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    actor_user_id VARCHAR(64) NOT NULL,
    actor_role    VARCHAR(32) NOT NULL,
    action        VARCHAR(80) NOT NULL,
    entity_type   VARCHAR(64) NOT NULL,
    entity_id     VARCHAR(128) NOT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address    VARCHAR(64) NOT NULL DEFAULT '',
    prev_hash     VARCHAR(64) NOT NULL,
    row_hash      VARCHAR(64) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_tenant_seq ON audit_logs (tenant_id, log_id ASC);

CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is cryptographically immutable; UPDATE and DELETE are forbidden.';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();

-- -----------------------------------------------------------------------------
-- 12. agent_runs (Stateful LangGraph agent execution trace & latency audit)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    agent_name         VARCHAR(96) NOT NULL,
    trigger_source     VARCHAR(64) NOT NULL,
    initiated_by       VARCHAR(160) NOT NULL DEFAULT 'system',
    input_summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    tool_trace_json    JSONB NOT NULL DEFAULT '[]'::jsonb,
    output_json        JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary_ta         TEXT NOT NULL DEFAULT '',
    summary_en         TEXT NOT NULL DEFAULT '',
    budget_cap_lakhs   DOUBLE PRECISION,
    status             VARCHAR(24) NOT NULL CHECK (status IN ('COMPLETED', 'RUNNING', 'FAILED')),
    latency_ms         INTEGER NOT NULL DEFAULT 0,
    started_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at       TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_tenant_time ON agent_runs (tenant_id, started_at DESC);

-- -----------------------------------------------------------------------------
-- 13. security_events (AI Cyber & Fraud Sentinel telemetry & threat alerts)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS security_events (
    event_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    event_type    VARCHAR(48) NOT NULL CHECK (
                      event_type IN (
                          'PHASH_REPLAY',
                          'GPS_TELEPORT',
                          'ISOLATION_FOREST_ANOMALY',
                          'BLOCK_SCOPE_DENIED',
                          'RATE_LIMIT',
                          'REFRESH_REUSE',
                          'PROMPT_INJECTION'
                      )
                  ),
    severity      VARCHAR(16) NOT NULL CHECK (severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
    actor_email   VARCHAR(255),
    asset_uid     VARCHAR(96),
    anomaly_score DOUBLE PRECISION,
    details_ta    TEXT NOT NULL DEFAULT '',
    details_en    TEXT NOT NULL DEFAULT '',
    blocked       BOOLEAN NOT NULL DEFAULT TRUE,
    detected_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_security_events_tenant_time ON security_events (tenant_id, detected_at DESC);

-- -----------------------------------------------------------------------------
-- 14. model_registry (Trained ML/CV/Sentinel artifact provenance & metrics)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_registry (
    model_id     VARCHAR(96) PRIMARY KEY,
    tenant_id    VARCHAR(64) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    name         VARCHAR(160) NOT NULL,
    version      VARCHAR(64) NOT NULL,
    task         VARCHAR(80) NOT NULL,
    artifact_uri TEXT NOT NULL,
    roc_auc      DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    f1_score     DOUBLE PRECISION,
    metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    status       VARCHAR(24) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SHADOW', 'DEPRECATED')),
    trained_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_model_registry_status ON model_registry (status, trained_at DESC);

-- -----------------------------------------------------------------------------
-- 15. weather_observations (Real Open-Meteo ERA5 + 16-day forecast per tenant)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS weather_observations (
    tenant_id        VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    obs_date         DATE NOT NULL,
    source           VARCHAR(24) NOT NULL CHECK (source IN ('ERA5_ARCHIVE', 'FORECAST')),
    precipitation_mm DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    temp_max_c       DOUBLE PRECISION,
    temp_min_c       DOUBLE PRECISION,
    wind_max_kmh     DOUBLE PRECISION,
    synced_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, obs_date)
);

CREATE INDEX IF NOT EXISTS idx_weather_obs_tenant_date ON weather_observations (tenant_id, obs_date DESC);

-- =============================================================================
-- NATIVE POSTGRESQL ROW-LEVEL SECURITY (RLS) POLICIES
-- Enforces strict tenant isolation via SET LOCAL app.current_tenant_id = :tid.
-- Fails closed (0 rows visible) whenever app.current_tenant_id is unset.
-- =============================================================================
DO $$
DECLARE
    tbl TEXT;
    rls_tables TEXT[] := ARRAY[
        'tenant_scoring_policies',
        'reference_schemes',
        'users',
        'refresh_tokens',
        'lgd_hierarchy',
        'assets_master',
        'works_ledger',
        'inspections_log',
        'citizen_reports',
        'audit_logs',
        'agent_runs',
        'security_events',
        'weather_observations'
    ];
BEGIN
    FOREACH tbl IN ARRAY rls_tables LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_%I ON %I', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY tenant_isolation_%I ON %I USING (tenant_id = NULLIF(current_setting(''app.current_tenant_id'', true), '''')) WITH CHECK (tenant_id = NULLIF(current_setting(''app.current_tenant_id'', true), ''''))',
            tbl,
            tbl
        );
    END LOOP;
END $$;

-- Shared + tenant-scoped RLS for model_registry (allows platform-wide tenant_id IS NULL artifacts)
ALTER TABLE model_registry ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_registry FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_model_registry ON model_registry;
CREATE POLICY tenant_isolation_model_registry ON model_registry
    USING (tenant_id IS NULL OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), ''))
    WITH CHECK (tenant_id IS NULL OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), ''));
