# KKH-25 Remediation Baseline (Phase 0)

## 1. Architecture & Inventory
- **Frontend (`npm` 3-package workspace)**:
  - `packages/shared-core` (`@kkh25/shared-core`): Domain types, `ta`/`en` i18n, `LiveApiClient`.
  - `packages/react-gis-studio` (`@kkh25/react-gis-studio`): React 19 + MapLibre GL JS + Recharts GIS Studio (`mountGisDashboard`).
  - `apps/angular-shell` (`@kkh25/angular-shell`): Angular 22 standalone shell, Signals, Dexie.js offline outbox, `@angular/service-worker`.
- **Backend (`backend/`)**:
  - FastAPI (`backend/main.py`), 5 routers (`auth.py`, `assets.py`, `governance.py`, `public_interop.py`, `sync_ai.py`).
  - PostgreSQL 16 + PostGIS (`backend/db/schema.sql`, 15 tables, Alembic migrations).
  - Security (`backend/security/`): `auth.py`, `tenant.py`, `audit.py`, `sanitizer.py`, `firewall.py`, `blockchain.py`.
  - AI/ML & Agents (`backend/ai/`, `backend/analytics/`, `backend/agents/`, `backend/ml_training/`): 5 LangGraph agents (`orchestrator.py`, `inspection_agent.py`, `compliance_agent.py`, `intake_agent.py`, `agentops.py`), `mlops_pipeline.py`, `train_security_sentinel.py`, `train_cv_defects.py`, `train_monsoon_risk.py`.
- **CI/CD & Deploy**: `.github/workflows/ci-cd.yml`, `.github/workflows/mlops-retrain.yml`, `render.yaml`, `backend/deploy/tn_sdc_systemd.service`, `backend/deploy/nginx.conf`.

## 2. Baseline Verification Results
- `pytest backend/tests -q`: **34 passed, 2 skipped**
- `npm run test`: **5/5 unit tests passed** + **`ZERO-MOCK VERIFICATION GATE PASSED`**

## 3. Confirmed Bugs & Security Gaps (Targeted for Remediation)
1. **`backend/security/tenant.py` (`enforce_block_scope`)**: Fails open for `BLOCK_ENGINEER` / `FIELD_STAFF` when `assignedBlockCode` is empty.
2. **`backend/routers/assets.py`, `governance.py`, `public_interop.py`**: Ad-hoc RBAC checks; `PUBLIC_CITIZEN` not explicitly blocked from `/api/v1/assets` & `/api/v1/tiles/...`; `kkh18/import-survey` does not block cross-block imports.
3. **`backend/db/schema.sql`**: `model_registry` and `tenants` RLS coverage needs explicit audit/policy verification across all 15 tables.
4. **`apps/angular-shell/src/app/core/offline-db.service.ts`**: `getBootstrap(tenantId)` falls back to first cached tenant; stores need strict `tenantId + userId` scoping and logout purge.
5. **`packages/shared-core/src/services/apiClient.ts`**: `triggerMlopsRetrain()` double-serializes `JSON.stringify({records})` when `this.request()` already serializes or passes raw body.
6. **`apps/angular-shell/ngsw-config.json`**: Broad API caching needs to exclude authenticated/private/grievance endpoints.
7. **`backend/artifacts/model_manifest.json`**: Contains Windows backslash paths and labels `security_sentinel_iforest.joblib` with `ONNX` in its display name.
8. **`backend/main.py` (`_scheduled_sentinel_job`)**: Periodic Sentinel scan is a log-only stub.
