import {
  getAciForYear,
  getActiveDlpInfo,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
  type ConditionBand,
} from '@kkh25/shared-core';

export interface ConditionVisual {
  hex: string;
  bgHex: string;
  textClass: string;
  bgClass: string;
  borderClass: string;
}

export const CONDITION_VISUALS: Record<ConditionBand, ConditionVisual> = {
  GOOD: {
    hex: '#15803D',
    bgHex: '#DCFCE7',
    textClass: 'text-[#15803D]',
    bgClass: 'bg-[#DCFCE7]',
    borderClass: 'border-[#BBF7D0]',
  },
  FAIR: {
    hex: '#A16207',
    bgHex: '#FEF9C3',
    textClass: 'text-[#A16207]',
    bgClass: 'bg-[#FEF9C3]',
    borderClass: 'border-[#FDE047]',
  },
  POOR: {
    hex: '#C2410C',
    bgHex: '#FFEDD5',
    textClass: 'text-[#C2410C]',
    bgClass: 'bg-[#FFEDD5]',
    borderClass: 'border-[#FDBA74]',
  },
  CRITICAL: {
    hex: '#B91C1C',
    bgHex: '#FEE2E2',
    textClass: 'text-[#B91C1C]',
    bgClass: 'bg-[#FEE2E2]',
    borderClass: 'border-[#FCA5A5]',
  },
};

export function getBandColorHex(
  band: ConditionBand,
  aciBands?: readonly AciBandConfig[]
): string {
  const fromBootstrap = aciBands?.find((b) => b.band === band)?.hexColor;
  return fromBootstrap || CONDITION_VISUALS[band].hex;
}

export interface GeoJsonFeatureCollection {
  type: 'FeatureCollection';
  features: Array<{
    type: 'Feature';
    id?: string | number;
    properties: Record<string, unknown>;
    geometry:
      | {type: 'Point'; coordinates: [number, number]}
      | {type: 'LineString'; coordinates: [number, number][]}
      | {type: 'Polygon'; coordinates: [number, number][][]};
  }>;
}

export function buildAssetsGeoJson(
  assets: Asset[],
  year: number,
  selectedUid: string | null,
  highlightedUids: Set<string>,
  aciBands?: readonly AciBandConfig[]
): GeoJsonFeatureCollection {
  return {
    type: 'FeatureCollection',
    features: assets.map((asset) => {
      const aci = getAciForYear(asset, year);
      const band = resolveConditionBand(aci, aciBands);
      const dlp = getActiveDlpInfo(asset);
      return {
        type: 'Feature',
        id: asset.uid,
        properties: {
          uid: asset.uid,
          assetClass: asset.assetClass,
          nameTa: asset.nameTa,
          nameEn: asset.nameEn,
          aci,
          band,
          color: getBandColorHex(band, aciBands),
          monsoonRisk: asset.monsoonFailureRisk,
          coastal: asset.coastalExposure ? 1 : 0,
          activeDlp: dlp.isActive ? 1 : 0,
          isSelected: asset.uid === selectedUid ? 1 : 0,
          isOptimized: highlightedUids.has(asset.uid) ? 1 : 0,
        },
        geometry: asset.geometry,
      };
    }),
  };
}

export function buildMonsoonRiskGeoJson(assets: Asset[]): GeoJsonFeatureCollection {
  return {
    type: 'FeatureCollection',
    features: assets
      .filter((a) => a.monsoonFailureRisk >= 0.65 || a.coastalExposure)
      .map((asset) => ({
        type: 'Feature',
        properties: {
          uid: asset.uid,
          risk: asset.monsoonFailureRisk,
          coastal: asset.coastalExposure ? 1 : 0,
        },
        geometry: {
          type: 'Point',
          coordinates: asset.centroid,
        },
      })),
  };
}
