import React from 'react';
import {
  Calculator,
  ChevronLeft,
  CloudRain,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  getAciForYear,
  getActiveDlpInfo,
  getDict,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
  type AssetClass,
  type BlockMetadata,
  type ConditionBand,
  type Lang,
} from '@kkh25/shared-core';
import {CONDITION_VISUALS} from '../utils/conditionStyle';

const ASSET_CLASSES: AssetClass[] = [
  'RURAL_ROAD',
  'OHT',
  'DRAIN',
  'PUBLIC_BUILDING',
  'POND_TANK',
  'STREETLIGHT',
];

const CONDITION_FILTERS: Array<ConditionBand | 'ALL'> = [
  'ALL',
  'GOOD',
  'FAIR',
  'POOR',
  'CRITICAL',
];

interface FilterRailProps {
  lang: Lang;
  blocks: BlockMetadata[];
  aciBands?: readonly AciBandConfig[];
  allAssets: Asset[];
  filteredAssets: Asset[];
  loading: boolean;
  isOnline: boolean;
  snapshotYear: number;
  selectedBlock: string;
  searchQuery: string;
  activeClasses: Set<AssetClass>;
  conditionFilter: ConditionBand | 'ALL';
  monsoonLayerOn: boolean;
  clearanceMode: boolean;
  selectedAssetUid: string | null;
  onSelectBlock: (blockCode: string) => void;
  onSearchChange: (q: string) => void;
  onToggleClass: (cls: AssetClass) => void;
  onSelectCondition: (band: ConditionBand | 'ALL') => void;
  onToggleMonsoonLayer: () => void;
  onToggleClearanceMode: () => void;
  onOpenBudgetOptimizer: () => void;
  onSelectAsset: (asset: Asset) => void;
  onResetFilters: () => void;
  onCollapse: () => void;
}

const AssetClassGlyph: React.FC<{assetClass: AssetClass}> = ({assetClass}) => {
  switch (assetClass) {
    case 'RURAL_ROAD':
      return <span className="inline-block w-4 h-1 rounded-full bg-[#0F4C5C] shrink-0" aria-hidden="true" />;
    case 'DRAIN':
      return (
        <span
          className="inline-block w-4 h-0 border-t-2 border-dashed border-[#0284C7] shrink-0"
          aria-hidden="true"
        />
      );
    case 'OHT':
      return (
        <span
          className="inline-block w-3 h-3 rounded-full bg-[#0F4C5C] ring-2 ring-[#EEF6F8] shrink-0"
          aria-hidden="true"
        />
      );
    case 'STREETLIGHT':
      return (
        <span
          className="inline-block w-2.5 h-2.5 rotate-45 bg-[#D97706] shrink-0"
          aria-hidden="true"
        />
      );
    case 'PUBLIC_BUILDING':
      return (
        <span
          className="inline-block w-3.5 h-3 rounded-xs bg-[#0F4C5C]/25 border border-[#0F4C5C] shrink-0"
          aria-hidden="true"
        />
      );
    case 'POND_TANK':
      return (
        <span
          className="inline-block w-3.5 h-3 rounded-full bg-[#0EA5E9]/30 border border-[#0284C7] shrink-0"
          aria-hidden="true"
        />
      );
  }
};

export const FilterRail: React.FC<FilterRailProps> = ({
  lang,
  blocks,
  aciBands,
  allAssets,
  filteredAssets,
  loading,
  isOnline,
  snapshotYear,
  selectedBlock,
  searchQuery,
  activeClasses,
  conditionFilter,
  monsoonLayerOn,
  clearanceMode,
  selectedAssetUid,
  onSelectBlock,
  onSearchChange,
  onToggleClass,
  onSelectCondition,
  onToggleMonsoonLayer,
  onToggleClearanceMode,
  onOpenBudgetOptimizer,
  onSelectAsset,
  onResetFilters,
  onCollapse,
}) => {
  const t = getDict(lang);

  const classCounts = ASSET_CLASSES.reduce<Record<AssetClass, number>>((acc, cls) => {
    acc[cls] = allAssets.filter(
      (a) => a.assetClass === cls && (selectedBlock === 'ALL' || a.blockCode === selectedBlock)
    ).length;
    return acc;
  }, {} as Record<AssetClass, number>);

  return (
    <aside
      aria-label={t.gis.controlsTitle}
      className="w-[296px] max-w-[85vw] h-full bg-white border-r border-[#E2E8F0] flex flex-col shrink-0 z-20"
    >
      <div className="px-4 py-3 border-b border-[#E2E8F0] flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-900 truncate">{t.gis.controlsTitle}</h2>
        <button
          type="button"
          onClick={onCollapse}
          aria-label={t.gis.collapseRail}
          className="w-8 h-8 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900 flex items-center justify-center transition-colors shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-4">
        {/* Dynamic Tenant Block Selector */}
        <div className="space-y-1.5">
          <label htmlFor="kkh-block-select" className="block text-xs font-medium text-slate-600">
            {t.gis.blockLabel}
          </label>
          <select
            id="kkh-block-select"
            value={selectedBlock}
            onChange={(e) => onSelectBlock(e.target.value)}
            className="w-full h-9 px-2.5 text-xs font-medium bg-white border border-[#CBD5E1] rounded-lg text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]"
          >
            <option value="ALL">{t.gis.allBlocks}</option>
            {blocks.map((b) => (
              <option key={b.code} value={b.code}>
                {lang === 'ta' ? b.nameTa : b.nameEn}
              </option>
            ))}
          </select>
        </div>

        {/* Bilingual Search */}
        <div className="relative">
          <Search
            className="w-4 h-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder={t.gis.searchPlaceholder}
            aria-label={t.gis.searchPlaceholder}
            className="w-full h-9 pl-8 pr-3 text-xs bg-[#F8FAFC] border border-[#CBD5E1] rounded-lg text-slate-900 placeholder:text-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]"
          />
        </div>

        {/* Server-Backed Spatial Clearance & PuLP Optimizer */}
        <div className="grid grid-cols-1 gap-2">
          <button
            type="button"
            disabled={!isOnline}
            onClick={onToggleClearanceMode}
            aria-pressed={clearanceMode}
            className={`w-full min-h-[40px] px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition-colors border disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] ${
              clearanceMode
                ? 'bg-[#B91C1C] text-white border-[#991B1B]'
                : 'bg-[#0F4C5C] hover:bg-[#0B3945] text-white border-[#0F4C5C]'
            }`}
          >
            <ShieldAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{t.gis.spatialClearanceBtn}</span>
          </button>

          <button
            type="button"
            onClick={onOpenBudgetOptimizer}
            className="w-full min-h-[40px] px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 bg-[#EEF6F8] hover:bg-[#DCEEF2] text-[#0F4C5C] border border-[#0F4C5C]/20 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
          >
            <Calculator className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{t.gis.budgetOptimizerBtn}</span>
          </button>
        </div>

        {/* Asset Class Toggles */}
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-slate-600">{t.gis.assetLayers}</div>
          <div className="space-y-1">
            {ASSET_CLASSES.map((cls) => (
              <label
                key={cls}
                className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg hover:bg-slate-50 cursor-pointer text-xs"
              >
                <span className="flex items-center gap-2 min-w-0">
                  <input
                    type="checkbox"
                    checked={activeClasses.has(cls)}
                    onChange={() => onToggleClass(cls)}
                    className="w-3.5 h-3.5 rounded accent-[#0F4C5C] shrink-0"
                  />
                  <AssetClassGlyph assetClass={cls} />
                  <span className="text-slate-800 leading-snug">{t.assetClasses[cls]}</span>
                </span>
                <span className="text-[11px] font-medium text-slate-500 tabular-nums shrink-0">
                  {classCounts[cls]}
                </span>
              </label>
            ))}
          </div>
        </div>

        {/* Condition Band Filter */}
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-slate-600">{t.gis.conditionFilter}</div>
          <div className="flex flex-wrap gap-1.5">
            {CONDITION_FILTERS.map((band) => {
              const active = conditionFilter === band;
              return (
                <button
                  key={band}
                  type="button"
                  onClick={() => onSelectCondition(band)}
                  aria-pressed={active}
                  className={`px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors border whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] ${
                    active
                      ? 'bg-[#0F4C5C] text-white border-[#0F4C5C]'
                      : 'bg-white text-slate-700 border-[#E2E8F0] hover:bg-slate-50'
                  }`}
                >
                  {t.condition[band]}
                </button>
              );
            })}
          </div>
        </div>

        {/* Monsoon Risk Toggle */}
        <div className="pt-1 border-t border-[#E2E8F0]">
          <label className="flex items-start justify-between gap-2.5 py-2 cursor-pointer">
            <span className="flex items-start gap-2 min-w-0">
              <CloudRain className="w-4 h-4 text-[#C2410C] mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0">
                <span className="block text-xs font-semibold text-slate-900">
                  {t.gis.monsoonLayer}
                </span>
                <span className="block text-[11px] text-slate-500 leading-snug">
                  {t.gis.monsoonLayerHint}
                </span>
              </span>
            </span>
            <input
              type="checkbox"
              checked={monsoonLayerOn}
              onChange={onToggleMonsoonLayer}
              className="mt-1 w-4 h-4 accent-[#C2410C] shrink-0"
            />
          </label>
        </div>

        {/* Matching Assets List with Skeleton Loader */}
        <div className="pt-2 border-t border-[#E2E8F0] space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-700">
              {t.gis.quickAssetList} ({filteredAssets.length})
            </span>
            {(selectedBlock !== 'ALL' ||
              searchQuery.trim() !== '' ||
              conditionFilter !== 'ALL' ||
              activeClasses.size !== 6) && (
              <button
                type="button"
                onClick={onResetFilters}
                className="text-[11px] font-medium text-[#0F4C5C] hover:underline flex items-center gap-1"
              >
                <RotateCcw className="w-3 h-3" />
                {t.gis.resetFilters}
              </button>
            )}
          </div>

          {loading ? (
            <div className="space-y-2" aria-busy="true">
              {[0, 1, 2].map((idx) => (
                <div key={idx} className="h-16 rounded-lg bg-slate-100 animate-pulse" />
              ))}
            </div>
          ) : filteredAssets.length === 0 ? (
            <p className="text-xs text-slate-500 py-3">{t.gis.noMatchingAssets}</p>
          ) : (
            <ul className="space-y-1.5 pb-4">
              {filteredAssets.map((asset) => {
                const aci = getAciForYear(asset, snapshotYear);
                const band = resolveConditionBand(aci, aciBands);
                const vis = CONDITION_VISUALS[band];
                const dlp = getActiveDlpInfo(asset);
                const isSelected = asset.uid === selectedAssetUid;

                return (
                  <li key={asset.uid}>
                    <button
                      type="button"
                      onClick={() => onSelectAsset(asset)}
                      className={`w-full text-left p-2.5 rounded-lg border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] ${
                        isSelected
                          ? 'bg-[#EEF6F8] border-[#0F4C5C]'
                          : 'bg-white border-[#E2E8F0] hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-900 leading-snug line-clamp-2">
                          {lang === 'ta' ? asset.nameTa : asset.nameEn}
                        </span>
                        <span
                          className={`text-xs font-bold tabular-nums px-1.5 py-0.5 rounded shrink-0 ${vis.bgClass} ${vis.textClass}`}
                        >
                          {aci}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-1.5 text-[11px] text-slate-500">
                        <span className="font-mono-tabular truncate">{asset.uid}</span>
                        {dlp.isActive && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="inline-flex items-center gap-0.5 text-[#15803D] font-medium shrink-0">
                              <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                              DLP
                            </span>
                          </>
                        )}
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </aside>
  );
};
