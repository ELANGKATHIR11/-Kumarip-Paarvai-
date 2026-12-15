import React from 'react';
import {Calculator, MapPin, ShieldCheck, Users, WifiOff, X} from 'lucide-react';
import {
  getDict,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
  type BudgetPlan,
  type Lang,
} from '@kkh25/shared-core';
import {CONDITION_VISUALS} from '../utils/conditionStyle';

interface BudgetOptimizerDrawerProps {
  lang: Lang;
  aciBands?: readonly AciBandConfig[];
  isOnline: boolean;
  budgetLakhs: number;
  loading: boolean;
  error: string | null;
  plan: BudgetPlan | null;
  onBudgetChange: (nextBudget: number) => void;
  onRunOptimize: () => void;
  onFocusAsset: (asset: Asset) => void;
  onClose: () => void;
}

export const BudgetOptimizerDrawer: React.FC<BudgetOptimizerDrawerProps> = ({
  lang,
  aciBands,
  isOnline,
  budgetLakhs,
  loading,
  error,
  plan,
  onBudgetChange,
  onRunOptimize,
  onFocusAsset,
  onClose,
}) => {
  const t = getDict(lang);

  return (
    <aside
      aria-label={t.optimizer.title}
      data-testid="budget-optimizer-drawer"
      className="w-full sm:w-[400px] h-full bg-white border-l border-[#E2E8F0] shadow-lg flex flex-col shrink-0 z-30"
    >
      <div className="px-4 py-3.5 border-b border-[#E2E8F0] flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-sm font-bold text-[#0F4C5C]">
            <Calculator className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{t.optimizer.title}</span>
          </div>
          <p className="text-xs text-slate-500 mt-1 leading-relaxed">{t.optimizer.subtitle}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t.app.close}
          className="w-8 h-8 rounded-lg text-slate-500 hover:bg-slate-100 flex items-center justify-center shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Budget Input + Server Run CTA */}
      <div className="p-4 border-b border-[#E2E8F0] bg-[#F8FAFC] space-y-3">
        {!isOnline && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900 flex items-start gap-2">
            <WifiOff className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
            <span>{t.optimizer.offlineBlocked}</span>
          </div>
        )}

        <div className="flex items-center justify-between">
          <label htmlFor="budget-cap-slider" className="text-xs font-semibold text-slate-700">
            {t.optimizer.budgetLabel}
          </label>
          <span className="text-lg font-bold tabular-nums text-[#0F4C5C]">
            ₹{budgetLakhs} {t.drawer.lakhsUnit}
          </span>
        </div>

        <input
          id="budget-cap-slider"
          type="range"
          min={5}
          max={250}
          step={5}
          disabled={!isOnline}
          value={budgetLakhs}
          onChange={(e) => onBudgetChange(Number(e.target.value))}
          className="w-full accent-[#0F4C5C]"
        />

        <button
          type="button"
          disabled={!isOnline || loading}
          onClick={onRunOptimize}
          className="w-full h-10 rounded-lg bg-[#0F4C5C] hover:bg-[#0B3945] disabled:bg-slate-300 text-xs font-semibold text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          {loading ? t.optimizer.runningBtn : t.optimizer.runBtn}
        </button>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
            {error}
          </div>
        )}

        {plan && !loading && (
          <div className="grid grid-cols-2 gap-2 pt-1">
            <div className="bg-white border border-[#E2E8F0] rounded-lg p-2.5">
              <div className="text-[11px] text-slate-500">{t.optimizer.allocatedLabel}</div>
              <div className="text-sm font-bold tabular-nums text-slate-900">
                ₹{plan.allocatedLakhs.toFixed(1)}L{' '}
                <span className="text-[11px] font-normal text-slate-500">
                  (−₹{plan.remainingLakhs.toFixed(1)}L)
                </span>
              </div>
            </div>
            <div className="bg-white border border-[#E2E8F0] rounded-lg p-2.5">
              <div className="text-[11px] text-slate-500">{t.optimizer.riskReducedLabel}</div>
              <div className="text-sm font-bold tabular-nums text-[#15803D]">
                {plan.totalRiskReductionPct}%
              </div>
            </div>
            <div className="col-span-2 bg-white border border-[#E2E8F0] rounded-lg p-2.5 flex items-center justify-between">
              <span className="text-xs text-slate-600 flex items-center gap-1.5">
                <Users className="w-3.5 h-3.5 text-[#0F4C5C]" aria-hidden="true" />
                {t.optimizer.citizensImpactedLabel}
              </span>
              <span className="text-sm font-bold tabular-nums text-slate-900">
                {plan.totalCitizensImpacted.toLocaleString()}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Results Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {loading ? (
          <div className="space-y-2.5" aria-busy="true">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-16 rounded-lg bg-slate-100 animate-pulse" />
            ))}
          </div>
        ) : !plan ? (
          <p className="text-xs text-slate-500 text-center py-6">{t.optimizer.subtitle}</p>
        ) : (
          <>
            <div className="space-y-2">
              <h3 className="text-xs font-semibold text-slate-800">
                {t.optimizer.selectedWorks} ({plan.selectedItems.length})
              </h3>
              {plan.selectedItems.length === 0 ? (
                <p className="text-xs text-slate-500 py-3">{t.optimizer.noEligible}</p>
              ) : (
                <ul className="space-y-2">
                  {plan.selectedItems.map((item) => {
                    const band = resolveConditionBand(item.asset.currentAci, aciBands);
                    const vis = CONDITION_VISUALS[band];
                    return (
                      <li key={item.asset.uid}>
                        <button
                          type="button"
                          onClick={() => onFocusAsset(item.asset)}
                          className="w-full text-left p-3 rounded-lg border border-[#E2E8F0] hover:border-[#0F4C5C] hover:bg-[#EEF6F8]/40 transition-colors space-y-1"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="text-xs font-semibold text-slate-900 leading-snug">
                              {lang === 'ta' ? item.asset.nameTa : item.asset.nameEn}
                            </span>
                            <span className="text-xs font-bold tabular-nums text-[#0F4C5C] shrink-0">
                              ₹{item.costLakhs.toFixed(1)}L
                            </span>
                          </div>
                          <div className="flex items-center justify-between text-[11px] text-slate-500">
                            <span className="inline-flex items-center gap-1.5">
                              <span className={`font-semibold ${vis.textClass}`}>
                                ACI {item.asset.currentAci}
                              </span>
                              <span aria-hidden="true">·</span>
                              <span className="tabular-nums">
                                {item.citizensImpacted.toLocaleString()} {t.drawer.citizensServed}
                              </span>
                            </span>
                            <span className="inline-flex items-center gap-0.5 text-[#0F4C5C] font-medium">
                              <MapPin className="w-3 h-3" aria-hidden="true" />
                              {t.optimizer.viewOnMap}
                            </span>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {plan.skippedDlpAssets.length > 0 && (
              <div className="pt-3 border-t border-[#E2E8F0] space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#15803D]">
                  <ShieldCheck className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span>
                    {t.optimizer.skippedDlpTitle} ({plan.skippedDlpAssets.length})
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  {t.optimizer.skippedDlpNote}
                </p>
                <ul className="space-y-1.5">
                  {plan.skippedDlpAssets.map((a) => (
                    <li
                      key={a.uid}
                      className="px-2.5 py-2 rounded-lg bg-[#DCFCE7]/50 border border-[#BBF7D0] flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="text-slate-800 truncate">
                        {lang === 'ta' ? a.nameTa : a.nameEn}
                      </span>
                      <span className="font-mono-tabular text-[11px] text-[#15803D] shrink-0">
                        DLP
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
};
