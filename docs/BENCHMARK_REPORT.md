# குமரிப் பார்வை (*Kumarip Paarvai*) — SaaS Production & AI/ML Benchmark Report

## 1. Concurrent SaaS API Load & Latency Benchmark
Measured against live FastAPI + PostgreSQL 16 / PostGIS (`1,000` OSM assets, `20` requests / `5` concurrent workers per endpoint):

| Endpoint | HTTP Status | p50 Latency | p95 Latency | Throughput (RPS) |
| :--- | :---: | :---: | :---: | :---: |
| `GET /api/v1/health` | `200 OK` | `41.3 ms` | `135.2 ms` | `95.7 RPS` |
| `GET /api/v1/assets` (1,000 PostGIS assets) | `200 OK` | `355.9 ms` | `555.5 ms` | `13.4 RPS` |
| `POST /api/v1/analytics/optimize-budget` (PuLP 0–1 ILP) | `200 OK` | `433.0 ms` | `477.9 ms` | `11.7 RPS` |
| `GET /api/v1/security/audit-chain/verify` (SHA-256 chain) | `200 OK` | `28.0 ms` | `45.9 ms` | `134.1 RPS` |
| `GET /api/v1/assets?q=' OR 1=1--` (Native WAF SQLi Block) | `403 Forbidden` | `20.9 ms` | `46.7 ms` | `183.5 RPS` |

---

## 2. ML & DL Model Accuracy & Inference Benchmarks

| Model / Engine | Hardware / Format | Accuracy / Metric | Latency / Throughput | Status |
| :--- | :--- | :--- | :--- | :--- |
| **AI Cyber & Fraud Sentinel (`IsolationForest`)** | CPU (`joblib`, `2.03 MB`) | **F1: `0.8857`** · **Recall: `1.000`** · **Precision: `0.7949`** (synthetic spoof benchmark, `156` rows) | `< 15 ms` | **ACTIVE & SHA-256 VERIFIED** |
| **YOLO26n (`yolo26n.pt` → `yolo26n.onnx`)** | RTX 5060 (`416×416`, 100 iters) | `2.57M` params (`2.41M` fused ONNX, `9.4 MB`) | **`11.30 ms` / `88.5 FPS`** | **EXPORTED** (awaiting multi-class ground-truth boxes) |
| **PuLP 0–1 ILP Budget Optimizer** | CPU (`CBC` / exact fallback) | Protects **`179` active-DLP assets**, selects `10` priority assets (`₹51.5L` / `₹60L` cap, `7,590` citizens) | `11 ms` solver (`346 ms` full LangGraph agent) | **ACTIVE** |
| **Local Gemma 4 E2B (`gemma-4-E2B-it`)** | Local Transformers (`9/9` files) | Multimodal text + image engine (`Zero Ollama`) | Requires ≥16 GB Windows pagefile or 4-bit quant | **DOWNLOADED & WIRED** |
| **Monsoon Decay Ensemble (`CatBoost/LightGBM`)** | CPU | Reports `MODEL_NOT_TRAINED` honestly (zero fake outputs) | N/A | **BLOCKED** (Python 3.13 native DLL / needs historical failure labels) |

---

## 3. Automated Test Suite Summary
- **Backend (`pytest backend/tests -q`)**: **36 passed, 2 skipped** (Auth, RS256 JWT, RBAC, RLS, Storage, Engines, API Contracts, WAF, Merkle Proofs, 3-Tier PBFT Blockchain, All 5 LangGraph Agents).
- **Frontend (`npm run test` & `npm run build`)**: **5/5 unit tests passed** + **`ZERO-MOCK VERIFICATION GATE PASSED`** + production Angular 22 + React 19 bundle verified.
- **Live Chrome E2E Verification**: **0 console errors** across `/login`, `/dashboard`, `/field`, `/reports`, and `/asset/:qrToken`.
