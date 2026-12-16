# குமரிப் பார்வை (*Kumarip Paarvai*) — KKH-25 Panchayat Infrastructure Digital Twin

> **Sovereign, Cloud-First + Thin-Edge Multi-Tenant B2G GIS Digital Twin Platform**
> Built for the **District Rural Development Agency (DRDA), Kanniyakumari — Rural Development & Panchayat Raj (RD&PR) Department, Government of Tamil Nadu** (Problem ID: **KKH-25**).

<p align="center">
  <img src="docs/screenshots/dashboard-gis-twin.png" alt="குமரிப் பார்வை — Live Kanniyakumari GIS Digital Twin Command Center" width="100%" />
</p>

---

## 1. The Challenge & Solution

Information about Rural Development assets—**Rural Roads, Overhead Tanks (OHTs), Drains, Public Buildings, Ponds & Minor Tanks, and Streetlights**—is scattered across disconnected registers, making it difficult for officers to plan repairs, avoid duplicate funding, or track lifetime public spend (`₹`) per asset.

**குமரிப் பார்வை (*Kumarip Paarvai*)** puts every Panchayat asset on **one live PostGIS GIS Digital Twin**, pairing each physical asset's permanent **Canonical LGD Asset UID** with:

- **Standardized `0–100` Asset Condition Index (ACI)** & **2023–2026 Temporal Condition Timeline**
- **Automated Spatial Overlap & Active Contractor DLP Lockout Guardrail** (`RED_DLP_LOCKOUT` / `GREEN_CLEARED`)
- **Mathematical Repair Budget Optimization** via **PuLP 0–1 Integer Linear Programming** (excluding active-DLP assets)
- **3-Tap Offline-First Field PWA** (QR asset picker, edge blur/brightness check + WebP compression, Tamil voice notes, Dexie.js IndexedDB sync queue)
- **Login-Free Citizen QR Asset Health Cards** (`/asset/:qrToken`) for Gram Sabha & public transparency
- **Tamper-Evident Governance**: PostgreSQL SHA-256 hash-chained `audit_logs`, RS256-signed Merkle roots & inclusion proofs, and a 3-tier Permissioned Panchayat Governance PBFT consensus layer

---

## 2. System Architecture

```mermaid
flowchart TB
    subgraph Client["Hybrid Frontend (Angular 22 Shell + React 19 GIS Studio)"]
        DASH["GIS Command Center (/dashboard)\nMapLibre GL JS · MVT Tiles · 3D Tilt · TimeSlider · PuLP Drawer"]
        PWA["Offline Field PWA (/field)\nDexie.js Outbox · QR Scanner · Tamil Voice · WebP Gate"]
        QR["Public Citizen QR Card (/asset/:qrToken)\nLogin-Free Transparency & Defect Reporting"]
        REP["Governance & Reports Hub (/reports)\nGram Sabha PDF · SASTA Pack · QR Plates · AI/Security Telemetry"]
    end

    subgraph Sec["GovTech Security & Audit Layer"]
        WAF["Input Security Filter (SQLi / XSS / Traversal / SSRF)"]
        AUTH["Argon2id + RS256 JWT + Rotating HttpOnly Refresh Cookies + Fail-Closed RBAC"]
        AUDIT["SHA-256 Hash-Chained Audit Ledger + RS256 Merkle Proofs"]
        PBFT["3-Tier Permissioned Panchayat Governance Network\nPanchayat Node -> Block Validator -> District PBFT Quorum (2f+1)"]
    end

    subgraph Core["FastAPI Async Core + PostgreSQL 16 / PostGIS (RLS on All 15 Tables)"]
        API["FastAPI Routers (Auth, Assets/MVT, Sync/AI, Governance, Public Interop)"]
        DB[("PostgreSQL 16 + PostGIS\n1,000+ OSM Assets · Weather · Works · Inspections · Audit Logs")]
    end

    subgraph AI["AI / ML / DL & 5-Agent LangGraph Workforce"]
        AGENTS["5 LangGraph Agents\nInspection Triage · Compliance Guardrail · Monsoon Budget · Ecosystem Intake · Security Sentinel"]
        ML["IsolationForest Security Sentinel · PuLP 0-1 ILP Optimizer · YOLO26n ONNX"]
        GEMMA["Local Multimodal Gemma 4 E2B Engine (Transformers · Zero Ollama)"]
        MLOPS["Continuous MLOps Verification, Retraining & AgentOps Telemetry"]
    end

    DASH --> WAF
    PWA --> WAF
    QR --> WAF
    REP --> WAF
    WAF --> AUTH --> API
    API --> DB
    API --> AUDIT
    API --> PBFT
    API --> AGENTS
    AGENTS --> ML
    AGENTS --> GEMMA
    API --> MLOPS
```

---

## 3. Tech Stack (Zero Docker · Bare-Metal Windows & Linux)

- **Frontend**: Angular 22 (Standalone + Signals + `@angular/service-worker` + Tailwind CSS v4 + Dexie.js) + React 19 (Vite Library Mode + MapLibre GL JS + Recharts) + `@kkh25/shared-core` (Tamil `ta` default + English `en` i18n, zero-mock `LiveApiClient`).
- **Backend**: Python 3.11+ / FastAPI / SQLAlchemy Async / `asyncpg` / GeoAlchemy2 / PostgreSQL 16 + PostGIS + Native RLS across all 15 tables.
- **AI / ML / DL**: LangGraph (5 agents), `scikit-learn` (`IsolationForest`), `PuLP` (`CBC` 0–1 ILP), `YOLO26n` (`onnxruntime`), local `google/gemma-4-E2B-it` (`transformers`, zero Ollama), Open-Meteo ERA5 weather & AWS/Mapzen Terrarium DEM elevation.
- **CI/CD & Deployment**: GitHub Actions ([ci-cd.yml](.github/workflows/ci-cd.yml), [mlops-retrain.yml](.github/workflows/mlops-retrain.yml)), Render ([render.yaml](render.yaml)), and Sovereign TN SDC ([tn_sdc_systemd.service](backend/deploy/tn_sdc_systemd.service), [nginx.conf](backend/deploy/nginx.conf)).

---

## 4. Quick Start (Bare-Metal)

```bat
setup_all.bat
start_all.bat
```

Or run verification manually:

```bash
npm install
npm run build
npm run test
python -m pytest backend/tests -q
```

---

## 5. Verification & Audit Documentation

- [REMEDIATION_BASELINE.md](docs/REMEDIATION_BASELINE.md) · [REMEDIATION_REPORT.md](docs/REMEDIATION_REPORT.md) · [REMEDIATION_STATUS.md](docs/REMEDIATION_STATUS.md)
- [SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) · [AI_ML_VALIDATION_REPORT.md](docs/AI_ML_VALIDATION_REPORT.md) · [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) · [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
