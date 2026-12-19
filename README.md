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

    subgraph Sec["Rust/PyO3 Security Core (`kkh25_core`) + Local Firewall"]
        WAF["ReDoS-Safe Rust WAF (`RegexSet`, GIL Released) + Host Firewall Scripts"]
        AUTH["Argon2id + RS256 JWT + TOTP RFC 6238 MFA + Rotating HttpOnly Cookies"]
        RBAC["Fail-Closed 5-Role RBAC + Block-Scope BOLA/IDOR Checks"]
        AUDIT["SHA-256 Hash-Chained Audit Ledger + RS256 Merkle Proofs"]
    end

    subgraph Core["Lean Docker Runtime (`app`: 512MB cap, 1.05GB image) + PostGIS (`db`: 384MB cap)"]
        API["FastAPI Async Routers (Auth/MFA, Assets/MVT, Sync/AI, Governance, Public Interop)"]
        DB[("PostgreSQL 16 + PostGIS Alpine\nRLS on All 15 Tables · Internal Network Only")]
    end

    subgraph AI["Python AI / ML & Single Unified Playbook Agent"]
        AGENT["Unified Playbook Agent (`unified_agent.py` + `playbook.py`)\nBounded Ring-Buffer Memory (<1 MB) · Prompt-Injection Sanitizer\nInspection Triage · Compliance Guardrail · Monsoon Budget · Citizen Intake · Security Sentinel"]
        ML["LightGBM · Scikit-Learn · PuLP 0-1 ILP · ONNX Runtime"]
    end

    DASH --> WAF
    PWA --> WAF
    QR --> WAF
    REP --> WAF
    WAF --> AUTH --> RBAC --> API
    API --> DB
    API --> AUDIT
    API --> AGENT
    AGENT --> ML
```

---

## 3. Tech Stack (Rust/PyO3 + Lean Docker + Local Firewall)

- **Security & Core Native Engine**: Rust/PyO3 (`kkh25_core` in `rust-core/`) — ReDoS-safe WAF (`RegexSet`, GIL released), Argon2id, RFC 6238 TOTP MFA + recovery codes, fail-closed 5-role RBAC & block-scope checks, fast SHA-256 hashing.
- **Backend**: Python 3.11 / FastAPI / SQLAlchemy Async / `asyncpg` / GeoAlchemy2 / PostgreSQL 16 + PostGIS Alpine (`postgis/postgis:16-3.4-alpine`, internal network only, RLS on all 15 tables).
- **AI / ML & Unified Agent**: Single playbook-driven agent (`backend/agents/unified_agent.py` + `playbook.py`) with bounded temporary working memory (`<1 MB RAM`), `scikit-learn`, `lightgbm`, `PuLP` (`CBC` 0–1 ILP), `onnxruntime`, `langgraph`.
- **Docker & Firewall**: Multi-stage `Dockerfile` using lean `backend/requirements-serving.txt` (**1.05 GB image**, down from 2.35 GB), `docker-compose.yml` (**512 MB** `app` + **384 MB** `db` caps, read-only rootfs, log rotation), and host firewall scripts (`scripts/firewall_linux.sh`, `scripts/firewall_windows.ps1`).
- **Frontend**: Angular 22 + React 19 GIS Studio (MapLibre GL JS, Recharts, Dexie.js offline PWA, Tamil `ta` default + English `en` i18n).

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
