# குமரிப் பார்வை (*Kumarip Paarvai*) — KKH-25 Panchayat Infrastructure Digital Twin

> **Sovereign, Hybrid-Native (Rust/PyO3 + Python FastAPI), Low-Footprint Dockerized Multi-Tenant B2G GIS Digital Twin Platform**
> Built for the **District Rural Development Agency (DRDA), Kanniyakumari — Rural Development & Panchayat Raj (RD&PR) Department, Government of Tamil Nadu** (Problem ID: **KKH-25**).

<p align="center">
  <img src="docs/screenshots/dashboard-gis-twin.png" alt="குமரிப் பார்வை — Live Kanniyakumari GIS Digital Twin Command Center" width="100%" />
</p>

---

## 1. Executive Summary & Project Vision

Rural infrastructure data—covering **Rural Roads, Overhead Tanks (OHTs), Storm Drains, Public Buildings, Ponds & Minor Irrigation Tanks, and Streetlights**—is historically fragmented across paper registers, spreadsheets, and siloed departmental portals. That fragmentation leads to **duplicate sanctioning**, **missed Defect Liability Period (DLP) lockouts**, **unmonitored asset decay**, and **opaque public spending**.

**குமரிப் பார்வை (*Kumarip Paarvai*)** unifies every Panchayat asset onto a **single live PostGIS GIS Digital Twin** where each physical asset carries a permanent **Canonical LGD Asset UID**, a standardized **`0–100` Asset Condition Index (ACI)**, a **2023–2026 temporal health timeline**, and tamper-evident cryptographic audit history.

### What Makes This Architecture Production-Grade
- **Rust/PyO3 In-Process Security Core (`kkh25_core`)**: Instead of running heavy crypto, RBAC, MFA, and regex firewall scanning inside Python's GIL, all hot security paths execute in **compiled native Rust** (via PyO3) with the **GIL released** — zero extra container overhead, zero HTTP serialization hop, and linear-time ReDoS-safe WAF inspection.
- **Defense-in-Depth Local Firewalls**: Combines an in-process Rust `RegexSet` WAF (blocking SQLi, XSS, path traversal, and SSRF metadata probes), strict CORS/security headers, rate limiting, Docker internal bridge isolation (PostgreSQL has **no published host port**), and host-level firewall hardening scripts (`ufw` for Linux, Windows Defender `netsh`/PowerShell for Windows).
- **Single Unified Playbook AI Agent (`unified_agent.py` + `playbook.py`)**: Replaces 5 separate agent instances with **one lightweight playbook-driven orchestrator** capable of executing all 5 governance workflows (`inspection_triage`, `compliance_guardrail`, `monsoon_budget`, `ecosystem_intake`, `security_sentinel`). It maintains a **bounded FIFO ring-buffer working memory** (`max_entries_per_tenant=64`, `<1 MB RAM`) to reuse prior run context and latency metrics while sanitizing all free-text inputs against prompt injection.
- **Lean, Bounded Docker Footprint**: Multi-stage build compiling the Rust wheel (`opt-level = "z"`, `lto = true`, `strip = true`) into a slim Python 3.11 serving image (**1.05 GB**, down **55%** from 2.35 GB), running as a **non-root user** (`appuser`) on a **read-only root filesystem** with explicit RAM caps (`app`: **512 MB**, `db`: **384 MB**; live idle RAM: **~93 MiB total**) and `10m` log rotation.

---

## 2. Detailed End-to-End System Architecture

<p align="center">
  <img src="docs/screenshots/architecture-diagram.jpg" alt="குமரிப் பார்வை — Full Module Architecture Diagram (User Applications, API & Security, Governance & AI, Data & Models)" width="100%" />
</p>

```mermaid
flowchart TB
    subgraph Users["Actors & External Clients"]
        CIT["Citizen / Gram Sabha\n(Public QR Transparency)"]
        FIELD["Field Staff / Overseer\n(Offline-First PWA)"]
        ENG["Block Engineer\n(Block-Scoped BOLA/IDOR)"]
        ADMIN["DRDA Admin / Super Admin\n(District Governance & MFA)"]
    end

    subgraph Client["Frontend Layer (Angular 22 Shell + React 19 GIS Studio)"]
        DASH["GIS Command Center (/dashboard)\nMapLibre GL JS · MVT Vector Tiles · 3D Tilt · TimeSlider · PuLP Budget Drawer"]
        PWA["Offline Field PWA (/field)\nDexie.js IndexedDB Outbox · QR Scanner · Tamil Voice · WebP Compression"]
        QR["Citizen QR Health Card (/asset/:qrToken)\nLogin-Free Public Defect Reporting & History"]
        REP["Governance & Reports Hub (/reports)\nGram Sabha PDF · SASTA Pack · QR Plates · WAF & Agent Telemetry"]
    end

    subgraph HostFW["Layer 1: Host & Container Network Firewall"]
        NETFW["Linux UFW (scripts/firewall_linux.sh) / Windows Defender (scripts/firewall_windows.ps1)\nDefault-Deny Inbound · Blocks Direct External TCP 5432 & 8000"]
        DOCKER_NET["Docker Bridge Network (kkh25_internal)\napp exposed only on 127.0.0.1:8000 · db internal-only (no host port)"]
    end

    subgraph Runtime["Single Lean Docker Container: kkh25-app (512 MB RAM Cap · Read-Only RootFS · Non-Root appuser)"]
        direction TB
        subgraph FastAPI["Python 3.11 / FastAPI Async Core"]
            MW["Security Headers + Request-ID + SlowAPI Rate Limiter + Strict CORS"]
            ROUTERS["Domain Routers\n/api/v1/auth (+ /mfa/enroll, /mfa/verify)\n/api/v1/assets · /api/v1/sync · /api/v1/governance · /api/v1/public"]
            BRIDGE["Python Bridge (backend/security/rust_bridge.py)\nGraceful Fallback · Zero Serialization Overhead"]
        end

        subgraph RustCore["Rust/PyO3 Native Security Engine (rust-core/ -> kkh25_core.so)"]
            RWAF["ReDoS-Safe WAF (regex::RegexSet, GIL Released)\nSQLi · XSS · Path Traversal · SSRF Metadata"]
            RCRYPTO["Argon2id Hashing & Verification (GIL Released)\nSHA-256 Token & Audit Hash-Chaining"]
            RMFA["RFC 6238 TOTP MFA (HMAC-SHA1, ±1 Skew)\nConstant-Time Verify · 10 Single-Use Recovery Codes"]
            RRBAC["Fail-Closed 5-Role RBAC + Block-Scope Guard\nSAAS_SUPER_ADMIN · DRDA_ADMIN · BLOCK_ENGINEER · FIELD_STAFF · PUBLIC_CITIZEN"]
        end

        subgraph UnifiedAI["Single Unified Playbook Agent & Lean CPU ML"]
            AGENT["UnifiedPlaybookAgent (backend/agents/unified_agent.py)\nPrompt-Injection Sanitizer · Bounded Working Memory (64 entries/tenant, <1 MB RAM)"]
            PB["Playbook (backend/agents/playbook.py)\n1. inspection_triage\n2. compliance_guardrail (RED_DLP_LOCKOUT / GREEN_CLEARED)\n3. monsoon_budget (Eligible Non-DLP Selection)\n4. ecosystem_intake (Citizen QR Classification)\n5. security_sentinel (WAF & Login Anomaly Scoring)"]
            ML["CPU Inference Stack (requirements-serving.txt)\nLightGBM · Scikit-Learn · PuLP 0-1 ILP · ONNX Runtime · LangGraph"]
        end
    end

    subgraph DataLayer["Data Container: kkh25-db (postgis/postgis:16-3.4-alpine · 384 MB RAM Cap)"]
        PG[("PostgreSQL 16 + PostGIS\nshared_buffers=64MB · work_mem=4MB · max_connections=30\nNative RLS (app.current_tenant_id) on All 15 Tables\nUsers (+ MFA Columns) · Assets · Works · Inspections · Audit Hash Chain")]
        VOL[("Named Volume: kkh25_pgdata\nPersistent Across Restarts & VHDX Compaction")]
    end

    CIT --> QR
    FIELD --> PWA
    ENG --> DASH
    ADMIN --> DASH
    ADMIN --> REP

    DASH --> NETFW
    PWA --> NETFW
    QR --> NETFW
    REP --> NETFW

    NETFW --> DOCKER_NET --> MW
    MW --> BRIDGE
    BRIDGE --> RWAF
    RWAF --> ROUTERS
    ROUTERS --> BRIDGE
    BRIDGE --> RCRYPTO
    BRIDGE --> RMFA
    BRIDGE --> RRBAC
    ROUTERS --> AGENT
    AGENT --> PB
    AGENT --> ML
    ROUTERS -->|"SQLAlchemy Async + asyncpg + RLS set_config"| PG
    PG --- VOL
```

---

## 3. Core Components & Resource Footprint

### Live Verified Stack Footprint
| Container | Image | Role | Ports | RAM Limit | Live Idle RAM |
|---|---|---|---|---|---|
| `kkh25-app` | `kkh-25-panchayat-infrastructure-digital-twin-app:latest` (**1.05 GB**, down from **2.35 GB**) | FastAPI + Rust/PyO3 `kkh25_core` + Unified Playbook Agent | `127.0.0.1:8000->8000/tcp` | `512 MiB` | **~67 MiB** |
| `kkh25-db` | `postgis/postgis:16-3.4-alpine` | PostgreSQL 16 + PostGIS with RLS | Internal `5432/tcp` only | `384 MiB` | **~26 MiB** |
| **Total** | | | | **896 MiB max** | **~93 MiB idle** |

### Key Directories
- **`rust-core/`**: Compiled PyO3 crate (`Cargo.toml`, `pyproject.toml`, `src/lib.rs`) implementing Argon2id, RFC 6238 TOTP MFA, recovery codes, fail-closed RBAC/block-scope checks, linear-time WAF scanning, and SHA-256 hashing.
- **`backend/security/`**:
  - `rust_bridge.py` — thin Python bridge to `kkh25_core` with pure-Python fallback.
  - `firewall.py` — in-process WAF middleware backed by Rust `RegexSet`.
  - `auth.py` — RS256 JWT issuance/rotation, `HttpOnly; SameSite=Strict` refresh cookies, brute-force lockout, Rust SHA-256 token hashing.
  - `tenant.py` — fail-closed PostgreSQL RLS (`set_config('app.current_tenant_id', ..., true)`) and Rust-verified 5-role RBAC + BOLA/IDOR block scoping.
- **`backend/agents/`**:
  - `playbook.py` — structured objectives, guardrails, and output contracts for all 5 governance tasks.
  - `unified_agent.py` — single playbook dispatcher with prompt-injection sanitization and bounded FIFO temporary memory.
- **`backend/alembic/versions/0002_add_mfa_columns.py`**: Adds `mfa_enabled`, `mfa_secret_enc`, and `mfa_recovery_hashes` columns to `users`.
- **`backend/requirements-serving.txt`**: Lean production dependency set (excludes heavy plotting/training packages like `shap`, `matplotlib`, `plotly`, `numba`/`llvmlite`, `catboost`, `torch`, `ultralytics`).
- **`scripts/firewall_linux.sh` & `scripts/firewall_windows.ps1`**: Host-level firewall hardening scripts blocking direct external access to TCP `5432` and `8000`.
- **`Dockerfile`, `docker-compose.yml`, `.dockerignore`**: Multi-stage low-SSD, bounded-RAM container setup with log rotation (`max-size: 10m`, `max-file: 3`).

---

## 4. Quick Start (Docker)

```powershell
# Build the lean multi-stage image (compiles Rust/PyO3 wheel inside Stage 1)
docker compose build

# Start PostgreSQL/PostGIS and the FastAPI + Rust/PyO3 app
docker compose up -d

# Inspect live RAM & CPU footprint
docker stats --no-stream

# Health check
curl http://127.0.0.1:8000/health
```

### Keeping SSD Footprint Low on Windows (WSL2)
```powershell
docker builder prune -f
# Optional (Administrator PowerShell, after quitting Docker Desktop):
wsl --shutdown
# compact docker_data.vhdx via diskpart to return freed blocks to Windows
```

---

## 5. Verification & Audit Documentation

- [REMEDIATION_BASELINE.md](docs/REMEDIATION_BASELINE.md) · [REMEDIATION_REPORT.md](docs/REMEDIATION_REPORT.md) · [REMEDIATION_STATUS.md](docs/REMEDIATION_STATUS.md)
- [SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) · [AI_ML_VALIDATION_REPORT.md](docs/AI_ML_VALIDATION_REPORT.md) · [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) · [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
