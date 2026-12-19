import React from 'react';
import {AlertTriangle, CloudRain, Layers, ShieldCheck} from 'lucide-react';
import {getDict, type Lang} from '@kkh25/shared-core';

interface FloatingKpiBarProps {
  lang: Lang;
  totalCount: number;
  criticalCount: number;
  activeDlpCount: number;
  monsoonHighRiskCount: number;
  onQuickFilterCritical: () => void;
  onToggleMonsoonLayer: () => void;
  monsoonLayerOn: boolean;
}

export const FloatingKpiBar: React.FC<FloatingKpiBarProps> = ({
  lang,
  totalCount,
  criticalCount,
  activeDlpCount,
  monsoonHighRiskCount,
  onQuickFilterCritical,
  onToggleMonsoonLayer,
  monsoonLayerOn,
}) => {
  const t = getDict(lang);

  return (
    <div
      className="pointer-events-auto grid grid-cols-2 sm:grid-cols-4 bg-white/95 backdrop-blur-sm border border-[#E2E8F0] rounded-xl shadow-sm divide-y sm:divide-y-0 sm:divide-x divide-[#E2E8F0] overflow-hidden"
      data-testid="gis-kpi-bar"
    >
      <div className="px-3.5 py-2.5 flex items-center gap-2.5 min-w-0">
        <span className="w-8 h-8 rounded-lg bg-[#EEF6F8] text-[#0F4C5C] flex items-center justify-center shrink-0">
          <Layers className="w-4 h-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="text-[11px] text-slate-500 truncate">{t.gis.kpiTotal}</div>
          <div className="text-lg font-bold text-slate-900 tabular-nums leading-tight">{totalCount}</div>
        </div>
      </div>

      <button
        type="button"
        onClick={onQuickFilterCritical}
        className="px-3.5 py-2.5 flex items-center gap-2.5 min-w-0 text-left hover:bg-[#FEF2F2] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#B91C1C]"
      >
        <span className="w-8 h-8 rounded-lg bg-[#FEE2E2] text-[#B91C1C] flex items-center justify-center shrink-0">
          <AlertTriangle className="w-4 h-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="text-[11px] text-slate-500 truncate">{t.gis.kpiCritical}</div>
          <div className="text-lg font-bold text-[#B91C1C] tabular-nums leading-tight">{criticalCount}</div>
        </div>
      </button>

      <div className="px-3.5 py-2.5 flex items-center gap-2.5 min-w-0">
        <span className="w-8 h-8 rounded-lg bg-[#DCFCE7] text-[#15803D] flex items-center justify-center shrink-0">
          <ShieldCheck className="w-4 h-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="text-[11px] text-slate-500 truncate">{t.gis.kpiDlp}</div>
          <div className="text-lg font-bold text-[#15803D] tabular-nums leading-tight">{activeDlpCount}</div>
        </div>
      </div>

      <button
        type="button"
        onClick={onToggleMonsoonLayer}
        aria-pressed={monsoonLayerOn}
        className={`px-3.5 py-2.5 flex items-center gap-2.5 min-w-0 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#0F4C5C] ${
          monsoonLayerOn ? 'bg-[#FFF7ED]' : 'hover:bg-slate-50'
        }`}
      >
        <span className="w-8 h-8 rounded-lg bg-[#FFEDD5] text-[#C2410C] flex items-center justify-center shrink-0">
          <CloudRain className="w-4 h-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="text-[11px] text-slate-500 truncate">{t.gis.kpiMonsoon}</div>
          <div className="text-lg font-bold text-[#C2410C] tabular-nums leading-tight">
            {monsoonHighRiskCount}
          </div>
        </div>
      </button>
    </div>
  );
};
