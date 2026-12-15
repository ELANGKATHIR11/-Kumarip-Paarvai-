# KKH-25 Panchayat Infrastructure Digital Twin — Backend Operations Runbook

Production-hardened, zero-hardcoding FastAPI + PostgreSQL 16/PostGIS + CPU ONNX + LangGraph backend matched 1:1 to `packages/shared-core/src/services/apiClient.ts`.

## 1. Prerequisites
- Python **3.11+**
- **PostgreSQL 16 + PostGIS** (Neon, Supabase, Cloud SQL, or local PostgreSQL)
- No Dockerfiles required (native Python serving `< 400 MB` RAM via `requirements-cloud.txt`)

## 2. Environment & Key Generation
```bash
cp backend/.env.example backend/.env
python3 backend/scripts/generate_keys.py >> backend/.env
```
Configure `DATABASE_URL` and `ALLOWED_ORIGINS` in `backend/.env`. Optional cloud AI keys (`BHASHINI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`) can be added anytime; endpoints report `UNCONFIGURED` honestly when omitted.

## 3. Install Dependencies
- **Cloud / Production Serving (CPU-only, excludes `torch`/`ultralytics`):**
  ```bash
  pip install -r backend/requirements-cloud.txt
  ```
- **Local ML Training & Full Test Suite:**
  ```bash
  pip install -r backend/requirements-train.txt
  ```

## 4. Fetch Real Datasets, Migrate Schema & Bootstrap Tenant
```bash
# Download real OSM geometries + Open-Meteo ERA5/forecast weather (< 450 MB cap)
python3 backend/scripts/fetch_datasets.py --tenant-config backend/config/tenants/kanniyakumari.json

# Run PostgreSQL 16 + PostGIS + RLS migrations
alembic -c backend/alembic.ini upgrade head

# Optional: generate SAMPLE_INGESTED CSVs from downloaded real OSM geometries
python3 backend/scripts/bootstrap_tenant.py \
  --tenant-config backend/config/tenants/kanniyakumari.json \
  --generate-sample-ledger-csv backend/data/sample_csv \
  --max-assets 250

# Bootstrap tenant, policies, schemes, LGD blocks, assets, weather, initial DRDA_ADMIN & genesis audit block
python3 backend/scripts/bootstrap_tenant.py \
  --tenant-config backend/config/tenants/kanniyakumari.json \
  --works-csv backend/data/sample_csv/tn-kkh_sample_works_ledger.csv \
  --inspections-csv backend/data/sample_csv/tn-kkh_sample_inspections_log.csv \
  --data-provenance SAMPLE_INGESTED
```
If `BOOTSTRAP_ADMIN_PASSWORD` is not set in `.env`, the CLI generates a one-time random high-entropy password and prints it once to `stderr`.

## 5. Train & Quantize CPU ONNX Models
```bash
python3 backend/ml_training/run_all_trainers.py \
  --tenant-config backend/config/tenants/kanniyakumari.json \
  --trials 12 \
  --cv-epochs 12
```
Exported ONNX artifacts and SHA-256 digests are registered atomically in `backend/artifacts/model_manifest.json` and synced to `model_registry`.

## 6. Run API Server & Verify
```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000
curl -s http://localhost:8000/api/v1/health | python3 -m json.tool
```

## 7. Run Security, Contract & E2E Tests
```bash
PYTHONPATH=. python3 -m unittest discover -s backend/tests -v
npm test
```

## 8. Native Cloud Deployment (No Dockerfiles)
- **Render:** Connect repository using root `render.yaml` and populate `sync: false` secrets.
- **Railway / Buildpacks:** Point service to `backend/Procfile` and `backend/runtime.txt`.
