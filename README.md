# குமரிப் பார்வை (*Kumarip Paarvai*) — KKH-25 Panchayat Infrastructure Digital Twin

**குமரிப் பார்வை** (*Kumarip Paarvai*) is a sovereign, **Cloud-First + Thin-Edge Multi-Tenant B2G Digital Twin Platform** built for the **District Rural Development Agency (DRDA), Kanniyakumari — RD&PR Dept., Government of Tamil Nadu** (Problem ID: **KKH-25**).

It unifies scattered Rural Development asset records—**roads, overhead tanks (OHTs), drains, public buildings, ponds, and streetlights**—onto a single live PostGIS GIS map with **0–100 Asset Condition Index (ACI)** scoring, longitudinal work history, cumulative public expenditure (`₹`), active contractor DLP lockouts, offline-first field updates, and tamper-evident governance.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Edge["Thin-Edge & Citizen Layer"]
        PWA["Angular 22 Field PWA (Offline Dexie.js, QR, Tamil Voice, WebP)"]
        GIS["React 19 + MapLibre GL JS GIS Studio (MVT Tiles, 3D Tilt, TimeSlider)"]
        QR["Login-Free Citizen QR Health Card (/asset/:qrToken)"]
    end

    subgraph Security["GovTech Security & Audit Layer"]
        WAF["Native Input Security Filter (SQLi/XSS/SSRF)"]
        AUTH["Argon2id + RS256 JWT + Rotating HttpOnly Cookies"]
        CHAIN["3-Tier Permissioned Panchayat Blockchain (PBFT Quorum + Merkle Proofs)"]
    end

    subgraph Core["FastAPI + PostGIS + AI/ML Core"]
        API["FastAPI Async API + PostgreSQL 16 / PostGIS + Native RLS"]
        AGENTS["5-Agent LangGraph Workforce + AgentOps Telemetry"]
        ML["YOLO26n ONNX CV + IsolationForest Sentinel + PuLP 0-1 ILP Optimizer"]
    end

    PWA --> WAF
    GIS --> WAF
    QR --> WAF
    WAF --> AUTH --> API
    API --> AGENTS
    API --> ML
    API --> CHAIN
```

---

## Key Capabilities
- **Live GIS Digital Twin (`/dashboard`)**: 1,000+ real Kanniyakumari OSM geometries on PostGIS MVT tiles, 6 RD asset classes, 2023–2026 Temporal Condition Timeline, 3D tilt, GPS geolocate, and live coordinates.
- **Avoid Duplicate Works**: Automated spatial overlap + active contractor Defect Liability Period (`RED_DLP_LOCKOUT` / `GREEN_CLEARED`) guardrail.
- **Plan Repairs Mathematically**: PuLP 0–1 Integer Linear Program (`CBC`) budget optimizer excluding active-DLP assets.
- **3-Tap Offline Field PWA (`/field`)**: QR asset picker, edge blur/brightness check + WebP compression, Tamil voice notes, and Dexie.js offline sync queue.
- **Permissioned Panchayat Governance Blockchain**: 3-tier Panchayat → Block → District PBFT-style quorum consensus, external Merkle-root anchoring, and login-free public audit proof verification (`/api/v1/public/blockchain/verify/{tx_id}`).
- **CI/CD & MLOps**: GitHub Actions CI/CD, continuous data verification & retraining (`backend/ml_training/mlops_pipeline.py`), and AgentOps telemetry.

---

## Quick Start (Bare-Metal Windows / Linux — Zero Docker)

```bat
setup_all.bat
start_all.bat
```

Or manually:
```bash
npm install
npm run build
npm run test
python -m pytest backend/tests -q
```

---

## Verification & Documentation
- [REMEDIATION_BASELINE.md](docs/REMEDIATION_BASELINE.md) · [REMEDIATION_REPORT.md](docs/REMEDIATION_REPORT.md) · [REMEDIATION_STATUS.md](docs/REMEDIATION_STATUS.md)
- [SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) · [AI_ML_VALIDATION_REPORT.md](docs/AI_ML_VALIDATION_REPORT.md) · [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) · [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
