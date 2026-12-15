"""Fetch additional Kanniyakumari-wide OSM OHTs, public buildings, and streetlights."""

from __future__ import annotations

import csv
import json
import urllib.parse
import urllib.request
from pathlib import Path


def main() -> None:
    cfg = json.loads(Path("backend/config/tenants/kanniyakumari.json").read_text(encoding="utf-8"))
    min_lng, min_lat, max_lng, max_lat = cfg["map_bbox"]
    bbox = f"{min_lat},{min_lng},{max_lat},{max_lng}"
    query = f"""[out:json][timeout:60];
(
  node["man_made"="water_tower"]({bbox});
  way["man_made"="water_tower"]({bbox});
  node["highway"="street_lamp"]({bbox});
  node["amenity"~"school|community_centre|townhall|library|clinic"]({bbox});
  way["amenity"~"school|community_centre|townhall|library|clinic"]({bbox});
);
out center 600;"""

    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(
        "https://overpass-api.de/api/interpreter",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    resp = json.loads(urllib.request.urlopen(req, timeout=75).read().decode("utf-8"))
    elems = resp.get("elements", [])

    osm_path = Path("backend/data/gis/tn-kkh_osm.geojson")
    existing = json.loads(osm_path.read_text(encoding="utf-8"))
    seen = {f.get("id") for f in existing.get("features", [])}
    added = 0
    csv_rows = []
    for e in elems:
        tags = e.get("tags", {})
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        fid = f"{e['type']}/{e['id']}"
        cls = (
            "oht"
            if tags.get("man_made") == "water_tower"
            else ("streetlight" if tags.get("highway") == "street_lamp" else "building")
        )
        csv_rows.append({"osm_id": fid, "asset_class": cls, "name": tags.get("name", ""), "lat": lat, "lon": lon})
        if fid not in seen:
            seen.add(fid)
            existing["features"].append(
                {
                    "type": "Feature",
                    "id": fid,
                    "properties": {**tags, "kkh25_class": cls},
                    "geometry": {"type": "Point", "coordinates": [lon, lat]},
                }
            )
            added += 1

    osm_path.write_text(json.dumps(existing, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    csv_out = Path("backend/data/csv/tn-kkh_oht_buildings_streetlights.csv")
    csv_out.parent.mkdir(parents=True, exist_ok=True)
    with csv_out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["osm_id", "asset_class", "name", "lat", "lon"])
        w.writeheader()
        w.writerows(csv_rows)

    print(f"Added {added} new OSM features (total={len(existing['features'])}); CSV rows={len(csv_rows)}")


if __name__ == "__main__":
    main()
