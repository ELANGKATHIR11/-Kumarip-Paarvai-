import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {
  AlertCircle,
  ClipboardCheck,
  FileUp,
  RefreshCw,
  ShieldAlert,
  SlidersHorizontal,
  WifiOff,
  X,
} from 'lucide-react';
import {
  createApiClient,
  formatProblemMessage,
  getAciForYear,
  getActiveDlpInfo,
  getDict,
  resolveConditionBand,
  type Asset,
  type AssetClass,
  type BudgetPlan,
  type ClearanceVerdict,
  type ConditionBand,
  type GisDashboardProps,
  type SchemeCode,
} from '@kkh25/shared-core';
import {AssetDrawer} from './components/AssetDrawer';
import {BudgetOptimizerDrawer} from './components/BudgetOptimizerDrawer';
import {FilterRail} from './components/FilterRail';
import {FloatingKpiBar} from './components/FloatingKpiBar';
import {MapCanvas, type MapFocusTarget} from './components/MapCanvas';
import {SpatialClearanceModal} from './components/SpatialClearanceModal';
import {TimeSlider} from './components/TimeSlider';

const ALL_CLASSES: AssetClass[] = [
  'RURAL_ROAD',
  'OHT',
  'DRAIN',
  'PUBLIC_BUILDING',
  'POND_TANK',
  'STREETLIGHT',
];

export const GisDashboardApp: React.FC<GisDashboardProps> = ({
  lang,
  user,
  bootstrap,
  apiBaseUrl,
  getAccessToken,
  onRefreshToken,
  initialAssetUid,
  isOnline,
  cachedAssets,
  onAssetsLoaded,
  onNavigateToField,
  onNavigateToCitizenCard,
  onNavigateToReports,
  onToast,
}) => {
  const t = getDict(lang);
  const blocks = bootstrap?.blocks ?? [];
  const schemes = bootstrap?.schemes ?? [];
  const aciBands = bootstrap?.aciBands;

  const tokenRef = useRef(getAccessToken);
  const refreshRef = useRef(onRefreshToken);
  const onAssetsLoadedRef = useRef(onAssetsLoaded);
  tokenRef.current = getAccessToken;
  refreshRef.current = onRefreshToken;
  onAssetsLoadedRef.current = onAssetsLoaded;

  const api = useMemo(
    () =>
      createApiClient({
        apiBaseUrl,
        getAccessToken: () => tokenRef.current(),
        onRefreshToken: () => refreshRef.current(),
      }),
    [apiBaseUrl]
  );

  const [assets, setAssets] = useState<Asset[]>(() => cachedAssets);
  const [loadingAssets, setLoadingAssets] = useState<boolean>(isOnline);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [railOpen, setRailOpen] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  );
  const [selectedBlock, setSelectedBlock] = useState<string>(user.assignedBlockCode ?? 'ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [activeClasses, setActiveClasses] = useState<Set<AssetClass>>(() => new Set(ALL_CLASSES));
  const [conditionFilter, setConditionFilter] = useState<ConditionBand | 'ALL'>('ALL');
  const [monsoonLayerOn, setMonsoonLayerOn] = useState<boolean>(false);

  const snapshotYears = useMemo(() => {
    if (bootstrap?.snapshotYears && bootstrap.snapshotYears.length > 0) {
      return [...bootstrap.snapshotYears].sort((a, b) => a - b);
    }
    const yearSet = new Set<number>();
    assets.forEach((a) => a.aciHistory.forEach((s) => yearSet.add(s.year)));
    return Array.from(yearSet).sort((a, b) => a - b);
  }, [bootstrap, assets]);

  const [snapshotYear, setSnapshotYear] = useState<number>(() => new Date().getFullYear());
  const [isPlaying, setIsPlaying] = useState<boolean>(false);

  const [selectedAssetUid, setSelectedAssetUid] = useState<string | null>(initialAssetUid ?? null);
  const [savingAci, setSavingAci] = useState<boolean>(false);

  const [clearanceMode, setClearanceMode] = useState<boolean>(false);
  const [clearanceAssetUid, setClearanceAssetUid] = useState<string | null>(null);
  const [proposedScheme, setProposedScheme] = useState<SchemeCode>('');
  const [clearanceLoading, setClearanceLoading] = useState<boolean>(false);
  const [clearanceError, setClearanceError] = useState<string | null>(null);
  const [clearanceVerdict, setClearanceVerdict] = useState<ClearanceVerdict | null>(null);

  const [optimizerOpen, setOptimizerOpen] = useState<boolean>(false);
  const [budgetLakhs, setBudgetLakhs] = useState<number>(45);
  const [optimizerLoading, setOptimizerLoading] = useState<boolean>(false);
  const [optimizerError, setOptimizerError] = useState<string | null>(null);
  const [budgetPlan, setBudgetPlan] = useState<BudgetPlan | null>(null);

  const [focusTarget, setFocusTarget] = useState<MapFocusTarget | null>(null);

  // Sync default snapshot year & proposed scheme from dynamic tenant bootstrap
  useEffect(() => {
    if (snapshotYears.length > 0 && !snapshotYears.includes(snapshotYear)) {
      setSnapshotYear(snapshotYears[snapshotYears.length - 1]);
    }
  }, [snapshotYears, snapshotYear]);

  useEffect(() => {
    if (!proposedScheme && schemes.length > 0) {
      setProposedScheme(schemes[0].code);
    }
  }, [schemes, proposedScheme]);

  // Fetch live assets from FastAPI backend (or fall back honestly to IndexedDB snapshot offline)
  const fetchLiveAssets = useCallback(async () => {
    if (!isOnline) {
      setAssets(cachedAssets);
      setLoadingAssets(false);
      setLoadError(null);
      return;
    }
    setLoadingAssets(true);
    setLoadError(null);
    try {
      const list = await api.listAssets();
      setAssets(list);
      onAssetsLoadedRef.current?.(list);
    } catch (err) {
      setLoadError(formatProblemMessage(err, lang));
      if (cachedAssets.length > 0) {
        setAssets(cachedAssets);
      }
    } finally {
      setLoadingAssets(false);
    }
  }, [api, isOnline, cachedAssets, lang]);

  useEffect(() => {
    void fetchLiveAssets();
  }, [fetchLiveAssets]);

  // Honor deep-link initialAssetUid from Angular router
  useEffect(() => {
    if (!initialAssetUid) return;
    const found = assets.find((a) => a.uid === initialAssetUid);
    if (found) {
      setSelectedAssetUid(found.uid);
      setOptimizerOpen(false);
      setFocusTarget({center: found.centroid, zoom: 14.5, seq: Date.now()});
    }
  }, [initialAssetUid, assets]);

  // Escape key closes active modal or slide-over drawer
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (clearanceAssetUid) {
        setClearanceAssetUid(null);
      } else if (selectedAssetUid) {
        setSelectedAssetUid(null);
      } else if (optimizerOpen) {
        setOptimizerOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [clearanceAssetUid, selectedAssetUid, optimizerOpen]);

  // Temporal Time-Slider playback
  useEffect(() => {
    if (!isPlaying || snapshotYears.length < 2) return;
    const timer = window.setInterval(() => {
      setSnapshotYear((prev) => {
        const idx = snapshotYears.indexOf(prev);
        return snapshotYears[(idx + 1) % snapshotYears.length];
      });
    }, 1400);
    return () => window.clearInterval(timer);
  }, [isPlaying, snapshotYears]);

  // Live server Spatial Clearance check
  useEffect(() => {
    if (!clearanceAssetUid || !isOnline) {
      setClearanceVerdict(null);
      return;
    }
    let cancelled = false;
    setClearanceLoading(true);
    setClearanceError(null);
    setClearanceVerdict(null);

    api
      .checkSpatialClearance({
        assetUid: clearanceAssetUid,
        proposedScheme: proposedScheme || 'DEFAULT',
      })
      .then((res) => {
        if (!cancelled) setClearanceVerdict(res);
      })
      .catch((err) => {
        if (!cancelled) setClearanceError(formatProblemMessage(err, lang));
      })
      .finally(() => {
        if (!cancelled) setClearanceLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [api, clearanceAssetUid, proposedScheme, isOnline, lang]);

  const filteredAssets = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return assets.filter((asset) => {
      if (selectedBlock !== 'ALL' && asset.blockCode !== selectedBlock) return false;
      if (!activeClasses.has(asset.assetClass)) return false;
      const aci = getAciForYear(asset, snapshotYear);
      if (conditionFilter !== 'ALL' && resolveConditionBand(aci, aciBands) !== conditionFilter) {
        return false;
      }
      if (q) {
        const hay =
          `${asset.uid} ${asset.nameTa} ${asset.nameEn} ${asset.panchayatTa} ${asset.panchayatEn} ${asset.blockTa} ${asset.blockEn}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [assets, selectedBlock, activeClasses, conditionFilter, snapshotYear, searchQuery, aciBands]);

  const kpiMetrics = useMemo(() => {
    let critical = 0;
    let activeDlp = 0;
    let monsoonHigh = 0;
    for (const asset of filteredAssets) {
      if (resolveConditionBand(getAciForYear(asset, snapshotYear), aciBands) === 'CRITICAL') {
        critical++;
      }
      if (getActiveDlpInfo(asset).isActive) activeDlp++;
      if (asset.monsoonFailureRisk >= 0.7 || asset.coastalExposure) monsoonHigh++;
    }
    return {total: filteredAssets.length, critical, activeDlp, monsoonHigh};
  }, [filteredAssets, snapshotYear, aciBands]);

  const highlightedUids = useMemo(() => {
    if (!optimizerOpen || !budgetPlan) return new Set<string>();
    return new Set(budgetPlan.selectedItems.map((i) => i.asset.uid));
  }, [optimizerOpen, budgetPlan]);

  const selectedAsset = useMemo(
    () => (selectedAssetUid ? assets.find((a) => a.uid === selectedAssetUid) ?? null : null),
    [assets, selectedAssetUid]
  );

  const clearanceAsset = useMemo(
    () => (clearanceAssetUid ? assets.find((a) => a.uid === clearanceAssetUid) ?? null : null),
    [assets, clearanceAssetUid]
  );

  const handleSelectBlock = (blockCode: string) => {
    setSelectedBlock(blockCode);
    if (blockCode === 'ALL' && bootstrap) {
      setFocusTarget({bbox: bootstrap.mapBbox, seq: Date.now()});
    } else {
      const meta = blocks.find((b) => b.code === blockCode);
      if (meta) {
        setFocusTarget({center: meta.center, zoom: meta.zoom, seq: Date.now()});
      }
    }
  };

  const handleToggleClass = (cls: AssetClass) => {
    setActiveClasses((prev) => {
      const next = new Set(prev);
      if (next.has(cls)) next.delete(cls);
      else next.add(cls);
      return next;
    });
  };

  const handleSelectAsset = (asset: Asset) => {
    setFocusTarget({center: asset.centroid, zoom: 14.4, seq: Date.now()});
    if (clearanceMode) {
      setClearanceAssetUid(asset.uid);
      return;
    }
    setOptimizerOpen(false);
    setSelectedAssetUid(asset.uid);
  };

  const handleOverrideAci = async (uid: string, nextAci: number, note: string) => {
    setSavingAci(true);
    try {
      const updated = await api.verifyAssetAci(uid, {aci: nextAci, note: note || undefined});
      setAssets((prev) => {
        const nextList = prev.map((a) => (a.uid === updated.uid ? updated : a));
        onAssetsLoadedRef.current?.(nextList);
        return nextList;
      });
      onToast(t.drawer.hitlSavedToast, 'success');
    } catch (err) {
      onToast(formatProblemMessage(err, lang), 'error');
    } finally {
      setSavingAci(false);
    }
  };

  const handleRunBudgetOptimize = async () => {
    if (!isOnline) return;
    setOptimizerLoading(true);
    setOptimizerError(null);
    try {
      const result = await api.optimizeBudget({
        budgetLakhs,
        blockCode: selectedBlock === 'ALL' ? undefined : selectedBlock,
      });
      setBudgetPlan(result);
    } catch (err) {
      setOptimizerError(formatProblemMessage(err, lang));
    } finally {
      setOptimizerLoading(false);
    }
  };

  const handleResetFilters = () => {
    setSelectedBlock('ALL');
    setSearchQuery('');
    setActiveClasses(new Set(ALL_CLASSES));
    setConditionFilter('ALL');
  };

  return (
    <div
      className="relative w-full h-full flex overflow-hidden bg-[#F8FAFC]"
      data-testid="gis-dashboard-root"
    >
      {railOpen && (
        <div className="fixed inset-y-14 left-0 z-30 lg:static lg:inset-auto h-[calc(100vh-56px)] lg:h-full shadow-lg lg:shadow-none">
          <FilterRail
            lang={lang}
            blocks={blocks}
            aciBands={aciBands}
            allAssets={assets}
            filteredAssets={filteredAssets}
            loading={loadingAssets}
            isOnline={isOnline}
            snapshotYear={snapshotYear}
            selectedBlock={selectedBlock}
            searchQuery={searchQuery}
            activeClasses={activeClasses}
            conditionFilter={conditionFilter}
            monsoonLayerOn={monsoonLayerOn}
            clearanceMode={clearanceMode}
            selectedAssetUid={selectedAssetUid}
            onSelectBlock={handleSelectBlock}
            onSearchChange={setSearchQuery}
            onToggleClass={handleToggleClass}
            onSelectCondition={setConditionFilter}
            onToggleMonsoonLayer={() => setMonsoonLayerOn((v) => !v)}
            onToggleClearanceMode={() => {
              setClearanceMode((prev) => !prev);
              setOptimizerOpen(false);
            }}
            onOpenBudgetOptimizer={() => {
              setClearanceMode(false);
              setSelectedAssetUid(null);
              setOptimizerOpen(true);
            }}
            onSelectAsset={handleSelectAsset}
            onResetFilters={handleResetFilters}
            onCollapse={() => setRailOpen(false)}
          />
        </div>
      )}

      <div className="relative flex-1 h-full min-w-0">
        <MapCanvas
          lang={lang}
          bootstrap={bootstrap}
          apiBaseUrl={apiBaseUrl}
          getAccessToken={getAccessToken}
          assets={filteredAssets}
          snapshotYear={snapshotYear}
          selectedAssetUid={selectedAssetUid}
          highlightedUids={highlightedUids}
          monsoonLayerOn={monsoonLayerOn}
          focusTarget={focusTarget}
          onSelectAsset={handleSelectAsset}
        />

        {/* Top-Left Overlay Stack */}
        <div
          className={`pointer-events-none absolute top-3 left-3 z-10 flex flex-col items-start gap-2 ${
            selectedAsset || optimizerOpen ? 'right-44' : 'right-40'
          }`}
        >
          <div className="flex items-start gap-2 max-w-full">
            {!railOpen && (
              <button
                type="button"
                onClick={() => setRailOpen(true)}
                className="pointer-events-auto h-11 px-3 bg-white/95 hover:bg-white border border-[#E2E8F0] rounded-xl shadow-sm text-xs font-semibold text-[#0F4C5C] flex items-center gap-1.5 shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
              >
                <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
                <span className="hidden sm:inline">{t.gis.expandRail}</span>
              </button>
            )}

            <div className="min-w-0 max-w-full">
              <FloatingKpiBar
                lang={lang}
                totalCount={kpiMetrics.total}
                criticalCount={kpiMetrics.critical}
                activeDlpCount={kpiMetrics.activeDlp}
                monsoonHighRiskCount={kpiMetrics.monsoonHigh}
                onQuickFilterCritical={() =>
                  setConditionFilter((prev) => (prev === 'CRITICAL' ? 'ALL' : 'CRITICAL'))
                }
                onToggleMonsoonLayer={() => setMonsoonLayerOn((v) => !v)}
                monsoonLayerOn={monsoonLayerOn}
              />
            </div>
          </div>

          {!isOnline && (
            <div className="pointer-events-auto bg-amber-50 border border-amber-300 text-amber-900 px-3 py-2 rounded-lg shadow-xs flex items-center gap-2 text-xs font-medium max-w-xl">
              <WifiOff className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{t.app.offlineBanner}</span>
            </div>
          )}

          {loadError && (
            <div className="pointer-events-auto bg-red-50 border border-red-200 text-red-900 px-3 py-2 rounded-lg shadow-xs flex items-center gap-2 text-xs font-medium max-w-xl">
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span className="flex-1">{loadError}</span>
              <button
                type="button"
                onClick={() => void fetchLiveAssets()}
                className="px-2 py-1 rounded bg-white border border-red-200 text-red-800 hover:bg-red-100 text-[11px] font-semibold inline-flex items-center gap-1 shrink-0"
              >
                <RefreshCw className="w-3 h-3" />
                {t.app.retry}
              </button>
            </div>
          )}

          {clearanceMode && (
            <div className="pointer-events-auto bg-[#B91C1C] text-white px-3.5 py-2 rounded-lg shadow-md flex items-center gap-2.5 text-xs font-medium max-w-xl">
              <ShieldAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{t.gis.clearanceBanner}</span>
              <button
                type="button"
                onClick={() => setClearanceMode(false)}
                className="ml-auto px-2 py-0.5 rounded bg-white/20 hover:bg-white/30 text-xs font-semibold flex items-center gap-1 shrink-0"
              >
                <X className="w-3 h-3" />
                {t.gis.exitClearance}
              </button>
            </div>
          )}
        </div>

        {/* Honest 0-Asset Empty State Card */}
        {!loadingAssets && !loadError && assets.length === 0 && (
          <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center p-4">
            <div className="pointer-events-auto max-w-md w-full bg-white/95 backdrop-blur-xs border border-[#E2E8F0] rounded-2xl shadow-md p-6 text-center space-y-3">
              <h3 className="text-sm font-bold text-slate-900">{t.gis.emptyTitle}</h3>
              <p className="text-xs text-slate-600 leading-relaxed">{t.gis.emptyDesc}</p>
              <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                {onNavigateToReports && (
                  <button
                    type="button"
                    onClick={onNavigateToReports}
                    className="h-9 px-3.5 rounded-lg bg-[#0F4C5C] hover:bg-[#0B3945] text-white text-xs font-semibold inline-flex items-center gap-1.5"
                  >
                    <FileUp className="w-3.5 h-3.5" aria-hidden="true" />
                    {t.gis.emptyActionReports}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onNavigateToField('')}
                  className="h-9 px-3.5 rounded-lg border border-[#0F4C5C] text-[#0F4C5C] hover:bg-[#EEF6F8] text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <ClipboardCheck className="w-3.5 h-3.5" aria-hidden="true" />
                  {t.gis.emptyActionField}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Bottom-Center Temporal Time-Slider */}
        {snapshotYears.length > 0 && (
          <div className="pointer-events-none absolute bottom-4 inset-x-0 z-10 flex justify-center px-3">
            <TimeSlider
              lang={lang}
              years={snapshotYears}
              year={snapshotYear}
              isPlaying={isPlaying}
              onSelectYear={(y) => {
                setIsPlaying(false);
                setSnapshotYear(y);
              }}
              onTogglePlay={() => setIsPlaying((p) => !p)}
            />
          </div>
        )}
      </div>

      {selectedAsset && !optimizerOpen && (
        <div className="fixed inset-y-14 right-0 z-30 xl:static xl:inset-auto h-[calc(100vh-56px)] xl:h-full">
          <AssetDrawer
            lang={lang}
            role={user.role}
            asset={selectedAsset}
            aciBands={aciBands}
            isOnline={isOnline}
            savingAci={savingAci}
            onClose={() => setSelectedAssetUid(null)}
            onOverrideAci={handleOverrideAci}
            onNavigateToField={onNavigateToField}
            onNavigateToCitizenCard={onNavigateToCitizenCard}
            onRunClearance={(a) => setClearanceAssetUid(a.uid)}
            onToast={onToast}
          />
        </div>
      )}

      {optimizerOpen && (
        <div className="fixed inset-y-14 right-0 z-30 xl:static xl:inset-auto h-[calc(100vh-56px)] xl:h-full">
          <BudgetOptimizerDrawer
            lang={lang}
            aciBands={aciBands}
            isOnline={isOnline}
            budgetLakhs={budgetLakhs}
            loading={optimizerLoading}
            error={optimizerError}
            plan={budgetPlan}
            onBudgetChange={setBudgetLakhs}
            onRunOptimize={() => void handleRunBudgetOptimize()}
            onFocusAsset={(a) => setFocusTarget({center: a.centroid, zoom: 14.5, seq: Date.now()})}
            onClose={() => setOptimizerOpen(false)}
          />
        </div>
      )}

      {clearanceAsset && (
        <SpatialClearanceModal
          lang={lang}
          asset={clearanceAsset}
          schemes={schemes}
          isOnline={isOnline}
          loading={clearanceLoading}
          error={clearanceError}
          verdict={clearanceVerdict}
          proposedScheme={proposedScheme}
          onSchemeChange={setProposedScheme}
          onClose={() => setClearanceAssetUid(null)}
        />
      )}
    </div>
  );
};
