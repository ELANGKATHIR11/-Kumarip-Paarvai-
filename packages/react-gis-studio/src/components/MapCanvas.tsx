import React, {useEffect, useRef, useState} from 'react';
import * as maplibregl from 'maplibre-gl';
import {Compass} from 'lucide-react';
import {
  getAciForYear,
  getDict,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
  type Lang,
  type TenantBootstrapConfig,
} from '@kkh25/shared-core';
import {
  buildAssetsGeoJson,
  buildMonsoonRiskGeoJson,
  getBandColorHex,
} from '../utils/conditionStyle';

export interface MapFocusTarget {
  center?: [number, number];
  zoom?: number;
  bbox?: [number, number, number, number];
  seq: number;
}

interface MapCanvasProps {
  lang: Lang;
  bootstrap: TenantBootstrapConfig | null;
  apiBaseUrl: string;
  getAccessToken: () => string | null;
  assets: Asset[];
  snapshotYear: number;
  selectedAssetUid: string | null;
  highlightedUids: Set<string>;
  monsoonLayerOn: boolean;
  focusTarget: MapFocusTarget | null;
  onSelectAsset: (asset: Asset) => void;
}

const NEUTRAL_WORLD_CENTER: [number, number] = [0, 20];
const NEUTRAL_WORLD_ZOOM = 2;

function buildPopupElement(title: string, uid: string, aci: number, color: string): HTMLDivElement {
  const wrapper = document.createElement('div');
  wrapper.style.maxWidth = '230px';

  const titleEl = document.createElement('div');
  titleEl.style.fontSize = '12px';
  titleEl.style.fontWeight = '600';
  titleEl.style.color = '#0F172A';
  titleEl.style.lineHeight = '1.4';
  titleEl.textContent = title;

  const metaRow = document.createElement('div');
  metaRow.style.marginTop = '4px';
  metaRow.style.display = 'flex';
  metaRow.style.alignItems = 'center';
  metaRow.style.justifyContent = 'space-between';
  metaRow.style.gap = '8px';
  metaRow.style.fontSize = '11px';
  metaRow.style.color = '#475569';

  const uidEl = document.createElement('span');
  uidEl.style.fontFamily = 'monospace';
  uidEl.textContent = uid;

  const aciEl = document.createElement('strong');
  aciEl.style.color = color;
  aciEl.textContent = `ACI ${aci}`;

  metaRow.appendChild(uidEl);
  metaRow.appendChild(aciEl);
  wrapper.appendChild(titleEl);
  wrapper.appendChild(metaRow);
  return wrapper;
}

export const MapCanvas: React.FC<MapCanvasProps> = ({
  lang,
  bootstrap,
  apiBaseUrl,
  getAccessToken,
  assets,
  snapshotYear,
  selectedAssetUid,
  highlightedUids,
  monsoonLayerOn,
  focusTarget,
  onSelectAsset,
}) => {
  const t = getDict(lang);
  const aciBands: readonly AciBandConfig[] | undefined = bootstrap?.aciBands;

  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const fittedBootstrapRef = useRef<string | null>(null);

  const assetsRef = useRef<Asset[]>(assets);
  const langRef = useRef<Lang>(lang);
  const yearRef = useRef<number>(snapshotYear);
  const bandsRef = useRef<readonly AciBandConfig[] | undefined>(aciBands);
  const apiBaseRef = useRef<string>(apiBaseUrl.replace(/\/+$/, ''));
  const tokenGetterRef = useRef(getAccessToken);
  const onSelectRef = useRef(onSelectAsset);

  const [mapReady, setMapReady] = useState(false);
  const [webglFailed, setWebglFailed] = useState(false);
  const [cursorCoords, setCursorCoords] = useState<{lat: number; lng: number; zoom: number} | null>(null);
  const [is3dTilt, setIs3dTilt] = useState(false);

  assetsRef.current = assets;
  langRef.current = lang;
  yearRef.current = snapshotYear;
  bandsRef.current = aciBands;
  apiBaseRef.current = apiBaseUrl.replace(/\/+$/, '');
  tokenGetterRef.current = getAccessToken;
  onSelectRef.current = onSelectAsset;

  // Mount MapLibre GL JS once
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let map: maplibregl.Map;
    try {
      if (typeof maplibregl.setWorkerUrl === 'function') {
        maplibregl.setWorkerUrl('/maplibre-gl-worker.mjs');
      }

      const initialCenter = bootstrap?.defaultCenter ?? NEUTRAL_WORLD_CENTER;
      const initialZoom = bootstrap?.defaultZoom ?? NEUTRAL_WORLD_ZOOM;

      map = new maplibregl.Map({
        container: el,
        center: initialCenter,
        zoom: initialZoom,
        minZoom: 2,
        maxZoom: 18,
        attributionControl: false,
        canvasContextAttributes: {preserveDrawingBuffer: true},
        transformRequest: (url) => {
          const base = apiBaseRef.current;
          if (base && url.startsWith(base)) {
            const token = tokenGetterRef.current();
            return {
              url,
              credentials: 'include',
              headers: token ? {Authorization: `Bearer ${token}`} : undefined,
            };
          }
          return {url};
        },
        style: {
          version: 8,
          transition: {duration: 320, delay: 0},
          sources: {
            'osm-positron-light': {
              type: 'raster',
              tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
              tileSize: 256,
              attribution: '© OpenStreetMap contributors',
            },
            'kk-assets': {
              type: 'geojson',
              data: buildAssetsGeoJson(
                assetsRef.current,
                yearRef.current,
                null,
                new Set(),
                bandsRef.current
              ),
            },
            'kk-monsoon': {
              type: 'geojson',
              data: buildMonsoonRiskGeoJson(assetsRef.current),
            },
          },
          layers: [
            {
              id: 'offline-land-bg',
              type: 'background',
              paint: {'background-color': '#F1F5F9'},
            },
            {
              id: 'osm-positron-tiles',
              type: 'raster',
              source: 'osm-positron-light',
              paint: {
                'raster-opacity': 0.88,
                'raster-saturation': -0.62,
                'raster-brightness-min': 0.14,
                'raster-contrast': -0.06,
              },
            },
            {
              id: 'monsoon-risk-halo',
              type: 'circle',
              source: 'kk-monsoon',
              layout: {visibility: 'none'},
              paint: {
                'circle-radius': ['interpolate', ['linear'], ['zoom'], 10, 14, 14, 38],
                'circle-color': ['case', ['==', ['get', 'coastal'], 1], '#0284C7', '#EA580C'],
                'circle-opacity': 0.22,
                'circle-stroke-width': 1.5,
                'circle-stroke-color': ['case', ['==', ['get', 'coastal'], 1], '#0369A1', '#C2410C'],
                'circle-stroke-opacity': 0.55,
              },
            },
            {
              id: 'assets-polygon-fill',
              type: 'fill',
              source: 'kk-assets',
              filter: ['==', ['geometry-type'], 'Polygon'],
              paint: {
                'fill-color': ['get', 'color'],
                'fill-opacity': ['case', ['==', ['get', 'isSelected'], 1], 0.52, 0.3],
                'fill-color-transition': {duration: 320, delay: 0},
              },
            },
            {
              id: 'assets-polygon-outline',
              type: 'line',
              source: 'kk-assets',
              filter: ['==', ['geometry-type'], 'Polygon'],
              paint: {
                'line-color': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  '#0F4C5C',
                  ['==', ['get', 'isSelected'], 1],
                  '#0F172A',
                  ['get', 'color'],
                ],
                'line-width': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  4,
                  ['==', ['get', 'isSelected'], 1],
                  3.5,
                  2,
                ],
                'line-color-transition': {duration: 320, delay: 0},
              },
            },
            {
              id: 'assets-line-casing',
              type: 'line',
              source: 'kk-assets',
              filter: ['==', ['geometry-type'], 'LineString'],
              layout: {'line-cap': 'round', 'line-join': 'round'},
              paint: {
                'line-color': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  '#0F4C5C',
                  ['==', ['get', 'isSelected'], 1],
                  '#0F172A',
                  '#FFFFFF',
                ],
                'line-width': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  10,
                  ['==', ['get', 'isSelected'], 1],
                  9,
                  6.5,
                ],
                'line-opacity': 0.9,
              },
            },
            {
              id: 'assets-road-line',
              type: 'line',
              source: 'kk-assets',
              filter: [
                'all',
                ['==', ['geometry-type'], 'LineString'],
                ['==', ['get', 'assetClass'], 'RURAL_ROAD'],
              ],
              layout: {'line-cap': 'round', 'line-join': 'round'},
              paint: {
                'line-color': ['get', 'color'],
                'line-width': 4.5,
                'line-color-transition': {duration: 320, delay: 0},
              },
            },
            {
              id: 'assets-drain-line',
              type: 'line',
              source: 'kk-assets',
              filter: [
                'all',
                ['==', ['geometry-type'], 'LineString'],
                ['==', ['get', 'assetClass'], 'DRAIN'],
              ],
              layout: {'line-cap': 'round', 'line-join': 'round'},
              paint: {
                'line-color': ['get', 'color'],
                'line-width': 3.5,
                'line-dasharray': [2, 1.5],
                'line-color-transition': {duration: 320, delay: 0},
              },
            },
            {
              id: 'assets-point-circle',
              type: 'circle',
              source: 'kk-assets',
              filter: ['==', ['geometry-type'], 'Point'],
              paint: {
                'circle-radius': [
                  'case',
                  ['==', ['get', 'isSelected'], 1],
                  10,
                  ['==', ['get', 'isOptimized'], 1],
                  9.5,
                  ['==', ['get', 'assetClass'], 'OHT'],
                  8,
                  6.5,
                ],
                'circle-color': ['get', 'color'],
                'circle-color-transition': {duration: 320, delay: 0},
                'circle-stroke-color': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  '#0F4C5C',
                  ['==', ['get', 'isSelected'], 1],
                  '#0F172A',
                  '#FFFFFF',
                ],
                'circle-stroke-width': [
                  'case',
                  ['==', ['get', 'isOptimized'], 1],
                  3.5,
                  ['==', ['get', 'isSelected'], 1],
                  3,
                  2,
                ],
              },
            },
          ],
        },
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    map.addControl(new maplibregl.NavigationControl({showCompass: true, visualizePitch: true}), 'bottom-right');
    map.addControl(new maplibregl.FullscreenControl(), 'bottom-right');
    map.addControl(
      new maplibregl.GeolocateControl({
        positionOptions: {enableHighAccuracy: true},
        trackUserLocation: true,
      }),
      'bottom-right'
    );
    map.addControl(new maplibregl.ScaleControl({maxWidth: 100, unit: 'metric'}), 'bottom-left');

    map.on('mousemove', (e: maplibregl.MapMouseEvent) => {
      setCursorCoords({
        lat: e.lngLat.lat,
        lng: e.lngLat.lng,
        zoom: map.getZoom(),
      });
    });
    map.on('zoomend', () => {
      const c = map.getCenter();
      setCursorCoords((prev) => ({
        lat: prev?.lat ?? c.lat,
        lng: prev?.lng ?? c.lng,
        zoom: map.getZoom(),
      }));
    });

    const popup = new maplibregl.Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 12,
    });
    popupRef.current = popup;

    const interactiveLayers = [
      'assets-road-line',
      'assets-drain-line',
      'assets-polygon-fill',
      'assets-point-circle',
    ];

    map.on('load', () => {
      setMapReady(true);

      interactiveLayers.forEach((layerId) => {
        map.on('mouseenter', layerId, (e: maplibregl.MapLayerMouseEvent) => {
          map.getCanvas().style.cursor = 'pointer';
          const feature = e.features?.[0];
          if (!feature) return;
          const uid = String(feature.properties?.uid ?? '');
          const matched = assetsRef.current.find((a) => a.uid === uid);
          if (!matched) return;
          const aci = getAciForYear(matched, yearRef.current);
          const title = langRef.current === 'ta' ? matched.nameTa : matched.nameEn;
          const band = resolveConditionBand(aci, bandsRef.current);
          const color = getBandColorHex(band, bandsRef.current);
          const domNode = buildPopupElement(title, matched.uid, aci, color);
          popup.setLngLat(e.lngLat).setDOMContent(domNode).addTo(map);
        });

        map.on('mouseleave', layerId, () => {
          map.getCanvas().style.cursor = '';
          popup.remove();
        });

        map.on('click', layerId, (e: maplibregl.MapLayerMouseEvent) => {
          const feature = e.features?.[0];
          if (!feature) return;
          const uid = String(feature.properties?.uid ?? '');
          const matched = assetsRef.current.find((a) => a.uid === uid);
          if (matched) onSelectRef.current(matched);
        });
      });
    });

    map.on('error', () => {
      // Non-fatal tile fetch failure when offline or backend unreachable
    });

    mapRef.current = map;

    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      popup.remove();
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  // Attach dynamic PostGIS MVT vector tile source & fit tenant map bounds on bootstrap arrival
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !bootstrap) return;

    if (
      bootstrap.capabilities.vectorTiles &&
      bootstrap.vectorTileUrlTemplate &&
      !map.getSource('tenant-mvt')
    ) {
      const tileUrl = bootstrap.vectorTileUrlTemplate.startsWith('http')
        ? bootstrap.vectorTileUrlTemplate
        : `${apiBaseRef.current}${bootstrap.vectorTileUrlTemplate}`;
      try {
        map.addSource('tenant-mvt', {
          type: 'vector',
          tiles: [tileUrl],
          minzoom: 8,
          maxzoom: 16,
        });
      } catch {
        // Ignore if source already exists or tile template invalid
      }
    }

    if (fittedBootstrapRef.current !== bootstrap.tenantId) {
      fittedBootstrapRef.current = bootstrap.tenantId;
      const [minLng, minLat, maxLng, maxLat] = bootstrap.mapBbox;
      if (maxLng > minLng && maxLat > minLat) {
        map.fitBounds(
          [
            [minLng, minLat],
            [maxLng, maxLat],
          ],
          {padding: 36, duration: 650}
        );
      } else {
        map.flyTo({center: bootstrap.defaultCenter, zoom: bootstrap.defaultZoom, duration: 650});
      }
    }
  }, [bootstrap, mapReady]);

  // Push live data updates into MapLibre GeoJSON sources
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const assetSource = map.getSource('kk-assets') as maplibregl.GeoJSONSource | undefined;
    if (assetSource) {
      assetSource.setData(
        buildAssetsGeoJson(assets, snapshotYear, selectedAssetUid, highlightedUids, aciBands)
      );
    }

    const monsoonSource = map.getSource('kk-monsoon') as maplibregl.GeoJSONSource | undefined;
    if (monsoonSource) {
      monsoonSource.setData(buildMonsoonRiskGeoJson(assets));
    }
  }, [assets, snapshotYear, selectedAssetUid, highlightedUids, aciBands, mapReady]);

  // Toggle Monsoon & Coastal Risk layer visibility
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    if (map.getLayer('monsoon-risk-halo')) {
      map.setLayoutProperty('monsoon-risk-halo', 'visibility', monsoonLayerOn ? 'visible' : 'none');
    }
  }, [monsoonLayerOn, mapReady]);

  // Smooth camera transitions when focusing block or asset
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !focusTarget) return;
    if (focusTarget.bbox) {
      const [minLng, minLat, maxLng, maxLat] = focusTarget.bbox;
      map.fitBounds(
        [
          [minLng, minLat],
          [maxLng, maxLat],
        ],
        {padding: 40, duration: 650}
      );
    } else if (focusTarget.center) {
      map.flyTo({
        center: focusTarget.center,
        zoom: focusTarget.zoom ?? 14,
        duration: 650,
        essential: true,
      });
    }
  }, [focusTarget, mapReady]);

  const handleRecenterDistrict = () => {
    const map = mapRef.current;
    if (!map || !bootstrap) return;
    const [minLng, minLat, maxLng, maxLat] = bootstrap.mapBbox;
    if (maxLng > minLng && maxLat > minLat) {
      map.fitBounds(
        [
          [minLng, minLat],
          [maxLng, maxLat],
        ],
        {padding: 36, duration: 650}
      );
    } else {
      map.flyTo({center: bootstrap.defaultCenter, zoom: bootstrap.defaultZoom, duration: 650});
    }
  };

  const handleToggle3dTilt = () => {
    const map = mapRef.current;
    if (!map) return;
    const next = !is3dTilt;
    setIs3dTilt(next);
    map.easeTo({pitch: next ? 45 : 0, duration: 450});
  };

  if (webglFailed) {
    return (
      <div
        className="w-full h-full bg-[#F1F5F9] flex flex-col items-center justify-center p-6"
        data-testid="gis-map-fallback"
      >
        <div className="max-w-lg w-full bg-white border border-[#E2E8F0] rounded-xl p-4 space-y-3">
          <div className="text-sm font-semibold text-slate-900">{t.gis.offlineBasemapNote}</div>
          <div className="grid grid-cols-2 gap-2 max-h-80 overflow-y-auto">
            {assets.map((a) => {
              const aci = getAciForYear(a, snapshotYear);
              return (
                <button
                  key={a.uid}
                  type="button"
                  onClick={() => onSelectAsset(a)}
                  className="p-2.5 text-left border border-[#E2E8F0] rounded-lg hover:bg-slate-50"
                >
                  <div className="text-xs font-semibold text-slate-900 truncate">
                    {lang === 'ta' ? a.nameTa : a.nameEn}
                  </div>
                  <div className="text-[11px] text-slate-500 font-mono-tabular">
                    {a.uid} · ACI {aci}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative w-full h-full" data-testid="gis-map-canvas">
      <div ref={containerRef} className="w-full h-full" />

      <div className="absolute top-3 right-3 z-10 flex flex-col items-end gap-1.5">
        {bootstrap && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleToggle3dTilt}
              aria-pressed={is3dTilt}
              className={`h-9 px-2.5 border rounded-lg shadow-xs text-xs font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] ${
                is3dTilt
                  ? 'bg-[#0F4C5C] text-white border-[#0F4C5C]'
                  : 'bg-white/95 hover:bg-white text-slate-700 border-[#E2E8F0]'
              }`}
            >
              {is3dTilt ? (lang === 'ta' ? '3D சாய்வு' : '3D 45°') : (lang === 'ta' ? '2D காட்சி' : '2D Flat')}
            </button>
            <button
              type="button"
              onClick={handleRecenterDistrict}
              className="h-9 px-3 bg-white/95 hover:bg-white border border-[#E2E8F0] rounded-lg shadow-xs text-xs font-medium text-slate-700 flex items-center gap-1.5 transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              <Compass className="w-3.5 h-3.5 text-[#0F4C5C]" aria-hidden="true" />
              {t.gis.recenterDistrict}
            </button>
          </div>
        )}

        <div className="hidden md:flex flex-col gap-1 mt-1 bg-white/95 backdrop-blur-sm border border-[#E2E8F0] rounded-lg px-2.5 py-2 text-[11px] text-slate-700 shadow-xs">
          <span className="font-semibold text-slate-500 text-[10px] mb-0.5">
            {t.gis.mapLegendTitle}
          </span>
          {(['GOOD', 'FAIR', 'POOR', 'CRITICAL'] as const).map((band) => (
            <span key={band} className="inline-flex items-center gap-1.5 whitespace-nowrap">
              <span
                className="w-2.5 h-2.5 rounded-xs shrink-0"
                style={{backgroundColor: getBandColorHex(band, aciBands)}}
                aria-hidden="true"
              />
              <span>{t.condition[band]}</span>
            </span>
          ))}
        </div>
      </div>
      {cursorCoords && (
        <div className="hidden sm:flex items-center gap-2 absolute bottom-10 left-3 z-10 bg-white/90 backdrop-blur-sm border border-[#E2E8F0] rounded-md px-2 py-1 text-[11px] font-mono text-slate-700 shadow-xs pointer-events-none">
          <span>
            {cursorCoords.lat.toFixed(4)}, {cursorCoords.lng.toFixed(4)}
          </span>
          <span className="text-slate-300">|</span>
          <span>Z{cursorCoords.zoom.toFixed(1)}</span>
        </div>
      )}
    </div>
  );
};
