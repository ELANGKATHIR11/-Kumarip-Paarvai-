"""Parameterized Auto Data Fetcher (< 500 MB hard disk budget).

Downloads real tenant-specific OpenStreetMap geometries (Overpass API),
real historical + forecast weather (Open-Meteo ERA5 + Forecast),
compact streamed CV training images (Hugging Face streaming=True),
and optional Tamil ASR regression evaluation audio clips (edge-tts).

Zero hardcoded district coordinates, names, or fake fallback datasets.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:  # pragma: no cover - optional in bare python bootstrap
    httpx = None  # type: ignore[assignment]

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover - optional progress bar

    def tqdm(iterable: Any, **_kwargs: Any) -> Any:  # type: ignore[misc]
        return iterable


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
DEFAULT_DATA_DIR = BACKEND_ROOT / "data"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class BudgetTracker:
    """Enforces hard disk byte budget across all fetched dataset artifacts."""

    root_dir: Path
    max_mb: int = 450
    _bytes_used: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.recalculate()

    @property
    def max_bytes(self) -> int:
        return self.max_mb * 1024 * 1024

    @property
    def used_mb(self) -> float:
        return round(self._bytes_used / (1024 * 1024), 2)

    @property
    def remaining_bytes(self) -> int:
        return max(0, self.max_bytes - self._bytes_used)

    def recalculate(self) -> int:
        total = 0
        for p in self.root_dir.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
        self._bytes_used = total
        return total

    def can_fit(self, incoming_bytes: int) -> bool:
        return (self._bytes_used + incoming_bytes) <= self.max_bytes

    def record_write(self, written_bytes: int) -> None:
        self._bytes_used += max(0, written_bytes)
        if self._bytes_used > self.max_bytes:
            raise RuntimeError(
                f"Dataset disk budget exceeded ({self.used_mb} MB > {self.max_mb} MB)."
            )


def _http_request_bytes(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 45.0,
    max_retries: int = 3,
) -> bytes:
    req_headers = {
        "User-Agent": "KKH25-DigitalTwin-DataFetcher/1.0 (+https://drda.tn.gov.in)",
        **(headers or {}),
    }
    last_exc: Exception | None = None

    for attempt in range(max_retries):
        try:
            if httpx is not None:
                with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                    resp = client.request(method, url, content=data, headers=req_headers)
                    resp.raise_for_status()
                    return resp.content
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_exc = exc
            sleep_s = min(8.0, (2**attempt) * 1.2)
            time.sleep(sleep_s)

    raise RuntimeError(f"HTTP {method} failed after {max_retries} attempts for {url}: {last_exc}")


def _build_overpass_query(south: float, west: float, north: float, east: float, timeout_s: int) -> str:
    bbox = f"{south},{west},{north},{east}"
    return f"""
[out:json][timeout:{timeout_s}];
(
  way["highway"~"^(residential|unclassified|tertiary|service|track)$"]({bbox});
  way["waterway"~"^(drain|ditch|canal)$"]({bbox});
  node["man_made"~"^(water_tower|storage_tank)$"]({bbox});
  way["man_made"~"^(water_tower|storage_tank)$"]({bbox});
  way["natural"="water"]({bbox});
  way["amenity"~"^(school|community_centre|townhall|clinic|public_building)$"]({bbox});
  node["highway"="street_lamp"]({bbox});
);
out body geom;
""".strip()


def _classify_osm_element(tags: dict[str, Any]) -> str | None:
    if tags.get("highway") == "street_lamp":
        return "STREETLIGHT"
    if tags.get("highway") in {"residential", "unclassified", "tertiary", "service", "track"}:
        return "RURAL_ROAD"
    if tags.get("waterway") in {"drain", "ditch", "canal"}:
        return "DRAIN"
    if tags.get("man_made") in {"water_tower", "storage_tank"}:
        return "OHT"
    if tags.get("natural") == "water":
        return "POND_TANK"
    if tags.get("amenity") in {"school", "community_centre", "townhall", "clinic", "public_building"}:
        return "PUBLIC_BUILDING"
    return None


def _osm_element_to_geojson_feature(elem: dict[str, Any]) -> dict[str, Any] | None:
    tags = elem.get("tags") or {}
    asset_class = _classify_osm_element(tags)
    if not asset_class:
        return None

    etype = elem.get("type")
    geometry: dict[str, Any] | None = None

    if etype == "node" and "lat" in elem and "lon" in elem:
        geometry = {"type": "Point", "coordinates": [round(float(elem["lon"]), 6), round(float(elem["lat"]), 6)]}
    elif etype == "way" and isinstance(elem.get("geometry"), list) and len(elem["geometry"]) >= 2:
        coords = [
            [round(float(pt["lon"]), 6), round(float(pt["lat"]), 6)]
            for pt in elem["geometry"]
            if "lat" in pt and "lon" in pt
        ]
        if len(coords) < 2:
            return None
        is_closed = coords[0] == coords[-1] and len(coords) >= 4
        if asset_class in {"POND_TANK", "PUBLIC_BUILDING"} and is_closed:
            geometry = {"type": "Polygon", "coordinates": [coords]}
        elif asset_class == "OHT":
            avg_lon = round(sum(c[0] for c in coords) / len(coords), 6)
            avg_lat = round(sum(c[1] for c in coords) / len(coords), 6)
            geometry = {"type": "Point", "coordinates": [avg_lon, avg_lat]}
        else:
            geometry = {"type": "LineString", "coordinates": coords}

    if geometry is None:
        return None

    return {
        "type": "Feature",
        "id": f"osm:{etype}:{elem.get('id')}",
        "properties": {
            "osm_id": elem.get("id"),
            "osm_type": etype,
            "asset_class": asset_class,
            "name_en": tags.get("name:en") or tags.get("name") or f"{asset_class} #{elem.get('id')}",
            "name_ta": tags.get("name:ta") or "",
            "surface": tags.get("surface") or "",
            "tags": tags,
        },
        "geometry": geometry,
    }


def fetch_osm_geojson(
    tenant_cfg: dict[str, Any], data_dir: Path, budget: BudgetTracker, force: bool = False
) -> dict[str, Any]:
    tenant_id = tenant_cfg["tenant_id"]
    out_path = data_dir / "gis" / f"{tenant_id}_osm.geojson"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if out_path.exists() and out_path.stat().st_size > 100 and not force:
        with out_path.open("r", encoding="utf-8") as fh:
            existing = json.load(fh)
        return {
            "status": "CACHED",
            "path": str(out_path.relative_to(REPO_ROOT)),
            "bytes": out_path.stat().st_size,
            "sha256": sha256_file(out_path),
            "feature_count": len(existing.get("features", [])),
        }

    ds = tenant_cfg["data_sources"]
    mirrors: list[str] = ds["overpass_mirrors"]
    bboxes: list[dict[str, Any]] = ds["overpass_bboxes"]
    timeout_s: int = int(ds.get("overpass_timeout_sec", 45))

    seen_ids: set[str] = set()
    features: list[dict[str, Any]] = []

    for box in tqdm(bboxes, desc="Overpass GIS bboxes"):
        query = _build_overpass_query(
            float(box["south"]),
            float(box["west"]),
            float(box["north"]),
            float(box["east"]),
            timeout_s,
        )
        encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
        raw_payload: bytes | None = None
        errors: list[str] = []

        parsed: dict[str, Any] | None = None
        for mirror in mirrors:
            try:
                raw_payload = _http_request_bytes(
                    mirror,
                    method="POST",
                    data=encoded,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=float(timeout_s + 15),
                    max_retries=2,
                )
                parsed = json.loads(raw_payload.decode("utf-8"))
                break
            except Exception as exc:
                errors.append(f"{mirror}: {exc}")

        if parsed is None:
            raise RuntimeError(
                f"All Overpass mirrors failed for bbox '{box.get('name')}'. "
                f"Check network connectivity and retry. Details: {' | '.join(errors)}"
            )

        for elem in parsed.get("elements", []):
            feat = _osm_element_to_geojson_feature(elem)
            if feat and feat["id"] not in seen_ids:
                seen_ids.add(feat["id"])
                features.append(feat)

    fc = {
        "type": "FeatureCollection",
        "metadata": {
            "tenant_id": tenant_id,
            "fetched_at": datetime.now(UTC).isoformat(),
            "source": "OpenStreetMap Overpass API",
            "feature_count": len(features),
        },
        "features": features,
    }
    serialized = json.dumps(fc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not budget.can_fit(len(serialized)):
        raise RuntimeError("Insufficient disk budget for Overpass GeoJSON export.")

    out_path.write_bytes(serialized)
    budget.record_write(len(serialized))

    return {
        "status": "DOWNLOADED",
        "path": str(out_path.relative_to(REPO_ROOT)),
        "bytes": len(serialized),
        "sha256": sha256_file(out_path),
        "feature_count": len(features),
    }


def fetch_open_meteo_weather(
    tenant_cfg: dict[str, Any], data_dir: Path, budget: BudgetTracker, force: bool = False
) -> dict[str, Any]:
    tenant_id = tenant_cfg["tenant_id"]
    out_path = data_dir / "weather" / f"{tenant_id}_weather.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if out_path.exists() and out_path.stat().st_size > 100 and not force:
        return {
            "status": "CACHED",
            "path": str(out_path.relative_to(REPO_ROOT)),
            "bytes": out_path.stat().st_size,
            "sha256": sha256_file(out_path),
        }

    lat = float(tenant_cfg["centroid_lat"])
    lon = float(tenant_cfg["centroid_lon"])
    ds = tenant_cfg["data_sources"]
    history_years = int(ds.get("weather_history_years", 3))
    forecast_days = int(ds.get("weather_forecast_days", 16))

    today = date.today()
    archive_end = today - timedelta(days=5)
    archive_start = archive_end - timedelta(days=365 * history_years)

    archive_url = (
        "https://archive-api.open-meteo.com/v1/archive?"
        + urllib.parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "start_date": archive_start.isoformat(),
                "end_date": archive_end.isoformat(),
                "daily": "precipitation_sum,temperature_2m_max,temperature_2m_min,wind_speed_10m_max",
                "timezone": "UTC",
            }
        )
    )
    forecast_url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "forecast_days": forecast_days,
                "daily": "precipitation_sum,temperature_2m_max,temperature_2m_min,wind_speed_10m_max",
                "timezone": "UTC",
            }
        )
    )

    archive_json = json.loads(_http_request_bytes(archive_url, timeout=45.0).decode("utf-8"))
    forecast_json = json.loads(_http_request_bytes(forecast_url, timeout=45.0).decode("utf-8"))

    rows_by_date: dict[str, dict[str, Any]] = {}
    for source_kind, payload in (("ERA5_ARCHIVE", archive_json), ("FORECAST", forecast_json)):
        daily = payload.get("daily") or {}
        times = daily.get("time") or []
        precips = daily.get("precipitation_sum") or []
        tmax = daily.get("temperature_2m_max") or []
        tmin = daily.get("temperature_2m_min") or []
        wmax = daily.get("wind_speed_10m_max") or []
        for idx, day_str in enumerate(times):
            rows_by_date[day_str] = {
                "date": day_str,
                "source": source_kind,
                "precipitation_mm": precips[idx] if idx < len(precips) else "",
                "temp_max_c": tmax[idx] if idx < len(tmax) else "",
                "temp_min_c": tmin[idx] if idx < len(tmin) else "",
                "wind_max_kmh": wmax[idx] if idx < len(wmax) else "",
            }

    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "date",
            "source",
            "precipitation_mm",
            "temp_max_c",
            "temp_min_c",
            "wind_max_kmh",
        ],
    )
    writer.writeheader()
    for day_key in sorted(rows_by_date.keys()):
        writer.writerow(rows_by_date[day_key])

    csv_bytes = buf.getvalue().encode("utf-8")
    if not budget.can_fit(len(csv_bytes)):
        raise RuntimeError("Insufficient disk budget for Open-Meteo weather CSV.")

    out_path.write_bytes(csv_bytes)
    budget.record_write(len(csv_bytes))

    return {
        "status": "DOWNLOADED",
        "path": str(out_path.relative_to(REPO_ROOT)),
        "bytes": len(csv_bytes),
        "sha256": sha256_file(out_path),
        "row_count": len(rows_by_date),
    }


def fetch_streamed_cv_dataset(
    tenant_cfg: dict[str, Any],
    data_dir: Path,
    budget: BudgetTracker,
    cv_max_mb: int = 70,
    force: bool = False,
) -> dict[str, Any]:
    cv_root = data_dir / "cv_dataset"
    yaml_path = cv_root / "data.yaml"
    images_train = cv_root / "images" / "train"
    images_val = cv_root / "images" / "val"
    labels_train = cv_root / "labels" / "train"
    labels_val = cv_root / "labels" / "val"

    for d in (images_train, images_val, labels_train, labels_val):
        d.mkdir(parents=True, exist_ok=True)

    ds_cfg = tenant_cfg["data_sources"]
    class_names: list[str] = ds_cfg.get("cv_class_names", ["road_pothole", "concrete_crack"])

    if yaml_path.exists() and any(images_train.glob("*.jpg")) and not force:
        return {
            "status": "CACHED",
            "path": str(yaml_path.relative_to(REPO_ROOT)),
            "train_images": len(list(images_train.glob("*.jpg"))),
            "val_images": len(list(images_val.glob("*.jpg"))),
        }

    try:
        from datasets import load_dataset
        from PIL import Image
    except ImportError:
        return {
            "status": "SKIPPED_MISSING_TRAIN_DEPS",
            "reason": "Install backend/requirements-train.txt (datasets, pillow) to stream Hugging Face CV dataset.",
            "path": str(cv_root.relative_to(REPO_ROOT)),
        }

    max_cv_bytes = min(cv_max_mb * 1024 * 1024, budget.remaining_bytes)
    used_cv_bytes = 0
    saved_count = 0
    source_reports: list[dict[str, Any]] = []

    for src in ds_cfg.get("cv_hf_sources", []):
        if used_cv_bytes >= max_cv_bytes:
            break
        dataset_id = src["dataset_id"]
        config_name = src.get("config")
        split = src.get("split", "train")
        class_id = int(src.get("target_class_id", 0))
        per_source_saved = 0

        try:
            stream = (
                load_dataset(dataset_id, config_name, split=split, streaming=True)
                if config_name
                else load_dataset(dataset_id, split=split, streaming=True)
            )
            for idx, sample in enumerate(stream):
                if per_source_saved >= 150 or used_cv_bytes >= max_cv_bytes:
                    break
                img_obj = sample.get("image")
                if img_obj is None:
                    continue
                if not isinstance(img_obj, Image.Image):
                    continue

                rgb = img_obj.convert("RGB").resize((640, 640))
                out_buf = io.BytesIO()
                rgb.save(out_buf, format="JPEG", quality=82)
                jpg_bytes = out_buf.getvalue()

                if (used_cv_bytes + len(jpg_bytes)) > max_cv_bytes or not budget.can_fit(len(jpg_bytes)):
                    break

                is_val = (saved_count % 5) == 0
                img_dir = images_val if is_val else images_train
                lbl_dir = labels_val if is_val else labels_train
                stem = f"{class_id}_{per_source_saved:04d}_{idx:05d}"

                img_file = img_dir / f"{stem}.jpg"
                lbl_file = lbl_dir / f"{stem}.txt"
                img_file.write_bytes(jpg_bytes)

                # Extract YOLO boxes if present in dataset schema
                yolo_lines: list[str] = []
                objects = sample.get("objects") or {}
                bboxes = objects.get("bbox") if isinstance(objects, dict) else None
                w_orig, h_orig = img_obj.size
                if isinstance(bboxes, list) and w_orig > 0 and h_orig > 0:
                    for b in bboxes:
                        if isinstance(b, (list, tuple)) and len(b) == 4:
                            x, y, bw, bh = [float(v) for v in b]
                            xc = max(0.0, min(1.0, (x + bw / 2.0) / w_orig))
                            yc = max(0.0, min(1.0, (y + bh / 2.0) / h_orig))
                            nw = max(0.01, min(1.0, bw / w_orig))
                            nh = max(0.01, min(1.0, bh / h_orig))
                            yolo_lines.append(f"{class_id} {xc:.6f} {yc:.6f} {nw:.6f} {nh:.6f}")

                lbl_bytes = ("\n".join(yolo_lines) + ("\n" if yolo_lines else "")).encode("utf-8")
                lbl_file.write_bytes(lbl_bytes)

                total_written = len(jpg_bytes) + len(lbl_bytes)
                used_cv_bytes += total_written
                budget.record_write(total_written)
                per_source_saved += 1
                saved_count += 1

            source_reports.append({"dataset_id": dataset_id, "saved": per_source_saved, "status": "OK"})
        except Exception as exc:
            source_reports.append({"dataset_id": dataset_id, "saved": per_source_saved, "status": f"ERROR: {exc}"})

    yaml_lines = [
        f"path: {cv_root.resolve()}",
        "train: images/train",
        "val: images/val",
        f"nc: {len(class_names)}",
        "names:",
        *[f"  {i}: {name}" for i, name in enumerate(class_names)],
    ]
    yaml_bytes = ("\n".join(yaml_lines) + "\n").encode("utf-8")
    yaml_path.write_bytes(yaml_bytes)
    budget.record_write(len(yaml_bytes))

    return {
        "status": "DOWNLOADED" if saved_count > 0 else "NO_IMAGES_STREAMED",
        "path": str(yaml_path.relative_to(REPO_ROOT)),
        "bytes": used_cv_bytes,
        "train_images": len(list(images_train.glob("*.jpg"))),
        "val_images": len(list(images_val.glob("*.jpg"))),
        "sources": source_reports,
    }


def generate_tamil_eval_audio(
    tenant_cfg: dict[str, Any], data_dir: Path, budget: BudgetTracker, force: bool = False
) -> dict[str, Any]:
    prompts_rel = tenant_cfg["data_sources"].get("eval_prompts_path", "backend/config/eval/prompts_ta.json")
    prompts_path = REPO_ROOT / prompts_rel
    if not prompts_path.exists():
        return {"status": "SKIPPED_NO_PROMPTS_FILE", "path": prompts_rel}

    try:
        import edge_tts
    except ImportError:
        return {
            "status": "SKIPPED_MISSING_EDGE_TTS",
            "reason": "Install backend/requirements-train.txt (edge-tts) to synthesize Tamil ASR eval clips.",
        }

    eval_dir = data_dir / "eval_audio"
    eval_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(prompts_path.read_text(encoding="utf-8"))
    voice = cfg.get("voice", "ta-IN-ValluvarNeural")

    async def _run() -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in cfg.get("prompts", []):
            clip_path = eval_dir / f"{item['id']}.mp3"
            if clip_path.exists() and not force:
                results.append({"id": item["id"], "status": "CACHED", "sha256": sha256_file(clip_path)})
                continue
            comm = edge_tts.Communicate(item["text_ta"], voice=voice)
            await comm.save(str(clip_path))
            size = clip_path.stat().st_size
            budget.record_write(size)
            results.append({"id": item["id"], "status": "GENERATED", "bytes": size, "sha256": sha256_file(clip_path)})
        return results

    clips = asyncio.run(_run())
    return {"status": "READY", "clip_count": len(clips), "clips": clips}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="KKH-25 Parameterized Zero-Hardcoding Dataset Fetcher (<500 MB cap)"
    )
    parser.add_argument(
        "--tenant-config",
        required=True,
        help="Path to external tenant JSON profile (e.g. backend/config/tenants/kanniyakumari.json)",
    )
    parser.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
        help="Target data directory (default: backend/data)",
    )
    parser.add_argument(
        "--max-disk-mb",
        type=int,
        default=int(os.environ.get("MAX_DATASET_DISK_MB", "450")),
        help="Hard disk budget ceiling in MB (default: 450)",
    )
    parser.add_argument(
        "--cv-max-mb",
        type=int,
        default=70,
        help="Maximum disk budget for streamed Hugging Face CV dataset in MB (default: 70)",
    )
    parser.add_argument("--skip-cv", action="store_true", help="Skip Hugging Face CV streaming")
    parser.add_argument("--skip-audio", action="store_true", help="Skip edge-tts Tamil eval clip generation")
    parser.add_argument("--force", action="store_true", help="Re-download even if cached in manifest")

    args = parser.parse_args()
    cfg_path = Path(args.tenant_config).resolve()
    if not cfg_path.exists():
        print(f"ERROR: Tenant config file not found: {cfg_path}", file=sys.stderr)
        return 1

    tenant_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    data_dir = Path(args.data_dir).resolve()
    budget = BudgetTracker(root_dir=data_dir, max_mb=args.max_disk_mb)

    manifest_path = data_dir / "manifest.json"
    manifest: dict[str, Any] = {
        "tenant_id": tenant_cfg["tenant_id"],
        "tenant_config": str(cfg_path.relative_to(REPO_ROOT)) if cfg_path.is_relative_to(REPO_ROOT) else str(cfg_path),
        "updated_at": datetime.now(UTC).isoformat(),
        "max_disk_mb": args.max_disk_mb,
        "artifacts": {},
    }

    print(f"[KKH-25] Fetching datasets for tenant '{tenant_cfg['tenant_id']}' (cap: {args.max_disk_mb} MB)...")
    manifest["artifacts"]["osm_geojson"] = fetch_osm_geojson(tenant_cfg, data_dir, budget, force=args.force)
    print(f"  -> OSM GeoJSON: {manifest['artifacts']['osm_geojson']}")

    manifest["artifacts"]["weather_csv"] = fetch_open_meteo_weather(tenant_cfg, data_dir, budget, force=args.force)
    print(f"  -> Open-Meteo Weather: {manifest['artifacts']['weather_csv']}")

    if not args.skip_cv:
        manifest["artifacts"]["cv_dataset"] = fetch_streamed_cv_dataset(
            tenant_cfg, data_dir, budget, cv_max_mb=args.cv_max_mb, force=args.force
        )
        print(f"  -> Streamed CV Dataset: {manifest['artifacts']['cv_dataset']}")

    if not args.skip_audio:
        manifest["artifacts"]["tamil_eval_audio"] = generate_tamil_eval_audio(
            tenant_cfg, data_dir, budget, force=args.force
        )
        print(f"  -> Tamil Eval Audio: {manifest['artifacts']['tamil_eval_audio']}")

    manifest["total_disk_used_mb"] = budget.used_mb
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[KKH-25] Manifest written to {manifest_path} (total disk used: {budget.used_mb} MB / {args.max_disk_mb} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
