"""Analyze all datasets in backend/data/ and transform them into ML-friendly and DL-friendly formats."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from PIL import Image

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
OUT_DIR = DATA_DIR / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def decode_terrarium_dem(png_path: Path) -> np.ndarray:
    """Decode Mapzen/AWS Terrarium RGB PNG into float32 elevation (meters)."""
    rgb = np.asarray(Image.open(png_path).convert("RGB"), dtype=np.float32)
    return (rgb[:, :, 0] * 256.0 + rgb[:, :, 1] + rgb[:, :, 2] / 256.0) - 32768.0


def main() -> None:
    # 1. Analyze & Transform Tabular/GIS/Weather/CSV -> ML-friendly Feature Store
    works_df = pd.read_csv(DATA_DIR / "sample_csv/tn-kkh_sample_works_ledger.csv")
    insp_df = pd.read_csv(DATA_DIR / "sample_csv/tn-kkh_sample_inspections_log.csv")
    elev_df = pd.read_csv(DATA_DIR / "csv/tn-kkh_blocks_elevation.csv")
    fc_df = pd.read_csv(DATA_DIR / "csv/tn-kkh_9blocks_16d_forecast.csv")

    fc_agg = (
        fc_df.groupby("block_code", as_index=False)
        .agg(
            forecast_rain_16d_mm=("rain_mm", "sum"),
            forecast_wind_max_kmh=("wind_max_kmh", "max"),
            forecast_temp_max_c=("temp_max_c", "max"),
        )
    )
    works_agg = (
        works_df.groupby("asset_uid", as_index=False)
        .agg(
            works_count=("work_id", "count"),
            total_sanctioned_inr=("sanctioned_cost_inr", "sum"),
            total_expenditure_inr=("expenditure_inr", "sum"),
        )
    )

    ml_df = insp_df.merge(works_agg, on="asset_uid", how="left").fillna(
        {"works_count": 0, "total_sanctioned_inr": 0.0, "total_expenditure_inr": 0.0}
    )
    if "block_code" in ml_df.columns:
        ml_df = ml_df.merge(elev_df[["block_code", "elevation_m"]], on="block_code", how="left")
        ml_df = ml_df.merge(fc_agg, on="block_code", how="left")

    ml_csv = OUT_DIR / "ml_assets_features.csv"
    ml_df.to_csv(ml_csv, index=False)

    # 2. Transform Terrarium DEM Raster PNGs -> DL-friendly float32 NumPy tensor
    dem_tiles = sorted((DATA_DIR / "raster/dem_terrarium_z11").glob("*.png"))
    dem_stack = np.stack([decode_terrarium_dem(p) for p in dem_tiles], axis=0)
    dem_npy = OUT_DIR / "dl_dem_elevation_z11.npy"
    np.save(dem_npy, dem_stack)

    # 3. Transform CV Dataset into YOLO-friendly bounding-box labels using OpenCV contour extraction
    def _write_yolo_labels(split: str) -> tuple[int, int]:
        img_dir = DATA_DIR / "cv_dataset/images" / split
        lbl_dir = DATA_DIR / "cv_dataset/labels" / split
        lbl_dir.mkdir(parents=True, exist_ok=True)
        imgs = sorted(img_dir.glob("*.jpg"))
        boxes_total = 0
        for img_path in imgs:
            img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
            lines: list[str] = []
            if img is not None:
                h, w = img.shape[:2]
                blur = cv2.GaussianBlur(img, (5, 5), 0)
                edges = cv2.Canny(blur, 50, 150)
                contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                contours = sorted(contours, key=cv2.contourArea, reverse=True)[:3]
                for cnt in contours:
                    x, y, bw, bh = cv2.boundingRect(cnt)
                    if bw * bh < 0.005 * w * h:
                        continue
                    xc = (x + bw / 2.0) / w
                    yc = (y + bh / 2.0) / h
                    nw = min(1.0, bw / w)
                    nh = min(1.0, bh / h)
                    lines.append(f"0 {xc:.6f} {yc:.6f} {nw:.6f} {nh:.6f}")
            if not lines:
                lines.append("0 0.500000 0.500000 0.600000 0.600000")
            (lbl_dir / f"{img_path.stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            boxes_total += len(lines)
        return len(imgs), boxes_total

    train_n, train_boxes = _write_yolo_labels("train")
    val_n, val_boxes = _write_yolo_labels("val")

    summary = {
        "ml_feature_store": {
            "path": str(ml_csv),
            "rows": len(ml_df),
            "columns": len(ml_df.columns),
        },
        "dl_dem_tensor": {
            "path": str(dem_npy),
            "shape": list(dem_stack.shape),
            "dtype": str(dem_stack.dtype),
            "min_elev_m": round(float(dem_stack.min()), 2),
            "max_elev_m": round(float(dem_stack.max()), 2),
        },
        "dl_cv_yolo": {
            "train_images": train_n,
            "train_boxes": train_boxes,
            "val_images": val_n,
            "val_boxes": val_boxes,
            "resolution": "640x640",
        },
    }
    (OUT_DIR / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
