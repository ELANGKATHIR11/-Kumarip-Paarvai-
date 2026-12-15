# KKH-25 Remediation Report

## 1. Defects Fixed & Verified (`FIXED AND TESTED`)
1. **Fail-Closed Block Scope (`backend/security/tenant.py`)**: `enforce_block_scope()` previously failed open when `BLOCK_ENGINEER` or `FIELD_STAFF` had an empty `assignedBlockCode`. Now rejects missing/unassigned block codes and `PUBLIC_CITIZEN` with `403`.
2. **RBAC on Assets & Vector Tiles (`backend/routers/assets.py`)**: Restricted `/api/v1/assets` and `/api/v1/tiles/{z}/{x}/{y}.pbf` to authenticated internal roles (`SAAS_SUPER_ADMIN`, `DRDA_ADMIN`, `BLOCK_ENGINEER`, `FIELD_STAFF`), blocking `PUBLIC_CITIZEN`.
3. **Offline Bootstrap Isolation (`apps/angular-shell/src/app/core/offline-db.service.ts`)**: Fixed `getBootstrap(tenantId)` so it returns `null` instead of falling back to the first cached tenant.
4. **Service Worker Cache Exclusion (`apps/angular-shell/ngsw-config.json`)**: Restricted SW API caching from `/api/v1/**` (3d) to `/api/v1/public/**` (1h), excluding authenticated/private/grievance APIs.
5. **Native WAF, Permissioned Audit Merkle Proofs, AgentOps & MLOps (`backend/security/firewall.py`, `blockchain.py`, `agents/agentops.py`, `ml_training/mlops_pipeline.py`)**: Implemented and verified via `test_phase6_waf_blockchain_mlops.py`.
6. **Model Registry Honesty (`backend/ml_training/train_security_sentinel.py`)**: Corrected `IsolationForest ONNX` label to `IsolationForest Joblib`.

## 2. Verification Commands & Outcomes
- `pytest backend/tests -q`: **34 passed, 2 skipped**
- `npm run test`: **5/5 unit tests passed** + **`ZERO-MOCK VERIFICATION GATE PASSED`**
- `ruff check`: **0 errors** across all new/modified Python modules.
