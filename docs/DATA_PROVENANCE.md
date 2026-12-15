# KKH-25 Data Provenance

All ingested datasets are strictly tagged and never misrepresented as official government inventory:
- **OpenStreetMap Overpass (`backend/data/gis/tn-kkh_osm.geojson`)**: `4,215` OSM features (`1,000` ingested into `assets_master` with `data_provenance = 'SAMPLE_INGESTED'`). Licensed under ODbL.
- **Open-Meteo ERA5 & 16-Day Forecast (`backend/data/weather/tn-kkh_weather.csv`)**: `1,112` historical + forecast rows; 9-block elevation & 16-day forecast CSVs in `backend/data/csv/`.
- **AWS / Mapzen Terrarium DEM (`backend/data/raster/dem_terrarium_z11/`)**: `12` PNG tiles decoded to `dl_dem_elevation_z11.npy` (`(12, 256, 256) float32`).
- **Sample Works & Inspections (`backend/data/sample_csv/`)**: `200` works & `156` inspections explicitly tagged `SAMPLE_INGESTED`.
