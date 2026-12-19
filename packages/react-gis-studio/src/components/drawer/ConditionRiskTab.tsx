import React, {useEffect, useState} from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {ShieldCheck, Users} from 'lucide-react';
import {
  getDict,
  sanitizeMediaUrl,
  type Asset,
  type Lang,
  type UserRole,
} from '@kkh25/shared-core';

interface ConditionRiskTabProps {
  lang: Lang;
  role: UserRole;
  asset: Asset;
  isOnline: boolean;
  savingAci: boolean;
  onOverrideAci: (assetUid: string, nextAci: number, note: string) => Promise<void>;
}

export const ConditionRiskTab: React.FC<ConditionRiskTabProps> = ({
  lang,
  role,
  asset,
  isOnline,
  savingAci,
  onOverrideAci,
}) => {
  const t = getDict(lang);
  const [overrideVal, setOverrideVal] = useState<number>(asset.currentAci);
  const [overrideNote, setOverrideNote] = useState<string>(asset.verifiedNote ?? '');
  const [imgFailed, setImgFailed] = useState<boolean>(false);

  useEffect(() => {
    setOverrideVal(asset.currentAci);
    setOverrideNote(asset.verifiedNote ?? '');
    setImgFailed(false);
  }, [asset.uid, asset.currentAci, asset.verifiedNote]);

  const safePhotoUrl = sanitizeMediaUrl(asset.photoUrl);
  const monsoonPct = Math.round(asset.monsoonFailureRisk * 100);
  const shapChartData = asset.shapFactors.map((f) => ({
    name: lang === 'ta' ? f.labelTa : f.labelEn,
    contribution: f.contribution,
  }));

  const handleVerifySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onOverrideAci(asset.uid, overrideVal, overrideNote);
  };

  return (
    <div className="space-y-5">
      {/* Live R2 / Backend Photo Preview with lightweight inline SVG fallback */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span className="font-medium text-slate-700">{t.drawer.latestPhoto}</span>
          <span className="tabular-nums">
            {t.drawer.lastInspected}: {asset.lastInspectedDate ?? t.drawer.neverInspected}
          </span>
        </div>
        <div className="relative aspect-[4/3] w-full rounded-lg overflow-hidden border border-[#E2E8F0] bg-slate-100">
          {safePhotoUrl && !imgFailed ? (
            <img
              src={safePhotoUrl}
              alt={lang === 'ta' ? asset.nameTa : asset.nameEn}
              referrerPolicy="no-referrer"
              onError={() => setImgFailed(true)}
              className="w-full h-full object-cover"
            />
          ) : (
            <div className="w-full h-full flex flex-col items-center justify-center text-slate-500 gap-2 p-4 text-center bg-slate-50">
              <svg
                viewBox="0 0 64 48"
                className="w-12 h-9 text-slate-400"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                aria-hidden="true"
              >
                <rect x="4" y="6" width="56" height="36" rx="4" />
                <circle cx="20" cy="18" r="4" />
                <path d="M8 38l14-12 10 8 12-10 12 14" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <span className="text-xs font-medium text-slate-600">{t.drawer.noPhotoYet}</span>
            </div>
          )}
          <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/75 via-black/35 to-transparent px-3 py-2 flex items-center justify-between text-[11px] text-white">
            <span>{lang === 'ta' ? asset.lengthOrCapacityTa : asset.lengthOrCapacityEn}</span>
            <span className="inline-flex items-center gap-1 tabular-nums">
              <Users className="w-3 h-3" aria-hidden="true" />
              {asset.citizensServed.toLocaleString()}
            </span>
          </div>
        </div>
      </div>

      {/* ACI Longitudinal Trend */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-slate-800">{t.drawer.aciTrend}</h3>
          {asset.verifiedByHuman && (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#15803D]">
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              {t.drawer.hitlVerified}
            </span>
          )}
        </div>
        {asset.aciHistory.length > 0 ? (
          <div className="h-36 w-full border border-[#E2E8F0] rounded-lg p-2 bg-[#F8FAFC]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={asset.aciHistory} margin={{top: 6, right: 10, left: -24, bottom: 0}}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="year" tick={{fontSize: 11, fill: '#475569'}} />
                <YAxis domain={[0, 100]} tick={{fontSize: 11, fill: '#475569'}} />
                <Tooltip
                  contentStyle={{fontSize: '12px', borderRadius: '8px', borderColor: '#E2E8F0'}}
                />
                <Area
                  type="monotone"
                  dataKey="aci"
                  stroke="#0F4C5C"
                  strokeWidth={2.5}
                  fill="#0F4C5C"
                  fillOpacity={0.14}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="text-xs text-slate-500 border border-[#E2E8F0] rounded-lg p-3 bg-[#F8FAFC]">
            {t.drawer.neverInspected}
          </p>
        )}
      </div>

      {/* Monsoon Failure Probability */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold text-slate-800">{t.drawer.monsoonRisk}</span>
          <span className="font-bold tabular-nums text-[#C2410C]">{monsoonPct}%</span>
        </div>
        <div className="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
          <div
            className="h-full rounded-full transition-all"
            style={{
              width: `${monsoonPct}%`,
              backgroundColor: monsoonPct >= 70 ? '#B91C1C' : monsoonPct >= 45 ? '#C2410C' : '#0F4C5C',
            }}
          />
        </div>
        {asset.coastalExposure && (
          <div className="text-[11px] font-medium text-[#0369A1]">{t.drawer.coastalTag}</div>
        )}
      </div>

      {/* Explainable SHAP Risk Factors */}
      <div className="space-y-2">
        <h3 className="text-xs font-semibold text-slate-800">{t.drawer.shapTitle}</h3>
        {shapChartData.length > 0 ? (
          <div className="h-44 w-full border border-[#E2E8F0] rounded-lg p-2 bg-[#F8FAFC]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={shapChartData}
                layout="vertical"
                margin={{top: 4, right: 16, left: 6, bottom: 4}}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" horizontal={false} />
                <XAxis type="number" unit="%" tick={{fontSize: 10, fill: '#475569'}} />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={132}
                  tick={{fontSize: 10, fill: '#334155'}}
                />
                <Tooltip
                  formatter={(val: unknown) => [`+${String(val)}%`, t.drawer.monsoonRisk]}
                  contentStyle={{fontSize: '12px', borderRadius: '8px', borderColor: '#E2E8F0'}}
                />
                <Bar dataKey="contribution" radius={[0, 4, 4, 0]} barSize={14} isAnimationActive={false}>
                  {shapChartData.map((_, idx) => (
                    <Cell
                      key={idx}
                      fill={idx === 0 ? '#B91C1C' : idx === 1 ? '#C2410C' : '#0F4C5C'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="text-xs text-slate-500 border border-[#E2E8F0] rounded-lg p-3 bg-[#F8FAFC]">
            {t.drawer.noShapData}
          </p>
        )}
      </div>

      {/* Human-in-the-Loop Verify / Override ACI (Live PATCH /api/v1/assets/{uid}/verify-aci) */}
      <form onSubmit={handleVerifySubmit} className="pt-3 border-t border-[#E2E8F0] space-y-2.5">
        <div className="flex items-center justify-between">
          <label htmlFor="hitl-aci-range" className="text-xs font-semibold text-slate-800">
            {t.drawer.hitlTitle}
          </label>
          <span className="text-sm font-bold tabular-nums text-[#0F4C5C]">ACI {overrideVal}</span>
        </div>
        <input
          id="hitl-aci-range"
          type="range"
          min={0}
          max={100}
          step={1}
          value={overrideVal}
          onChange={(e) => setOverrideVal(Number(e.target.value))}
          className="w-full accent-[#0F4C5C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        />
        <input
          type="text"
          value={overrideNote}
          onChange={(e) => setOverrideNote(e.target.value)}
          placeholder={t.drawer.hitlNotePlaceholder}
          aria-label={t.drawer.hitlNotePlaceholder}
          className="w-full h-9 px-3 text-xs border border-[#CBD5E1] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]"
        />
        <button
          type="submit"
          disabled={role === 'FIELD_STAFF' || !isOnline || savingAci}
          className="w-full min-h-[40px] px-4 py-2 rounded-lg text-xs font-semibold bg-[#0F4C5C] hover:bg-[#0B3945] disabled:bg-slate-300 text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] focus-visible:ring-offset-1"
        >
          {savingAci ? t.app.loading : t.drawer.hitlApply}
        </button>
      </form>
    </div>
  );
};
