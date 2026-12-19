# Stage 1: Build compiled Rust/PyO3 native security wheel (kkh25_core)
FROM python:3.11-slim AS rust-builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl build-essential pkg-config libssl-dev \
    && rm -rf /var/lib/apt/lists/* \
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal \
    && pip install --no-cache-dir maturin

ENV PATH="/root/.cargo/bin:${PATH}"

WORKDIR /build/rust-core
COPY rust-core/Cargo.toml rust-core/pyproject.toml ./
COPY rust-core/src ./src

RUN maturin build --release --out /build/wheels

# Stage 2: Minimal Python runtime (FastAPI + AI/ML CPU + compiled kkh25_core wheel)
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Minimal runtime libs for opencv-python-headless / pillow / argon2
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

WORKDIR /app

COPY backend/requirements-serving.txt ./backend/requirements-serving.txt
COPY --from=rust-builder /build/wheels/*.whl /tmp/wheels/

RUN pip install --no-cache-dir -r backend/requirements-serving.txt \
    && pip install --no-cache-dir /tmp/wheels/*.whl \
    && rm -rf /tmp/wheels

COPY backend ./backend

USER appuser
EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
