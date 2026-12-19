import React, {useState} from 'react';
import {AlertTriangle, Check, CheckCircle2, Copy, ShieldAlert, X} from 'lucide-react';
import {
  getActiveDlpInfo,
  getDict,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
  type Lang,
  type UserRole,
} from '@kkh25/shared-core';
import {CONDITION_VISUALS} from '../utils/conditionStyle';
import {ConditionRiskTab} from './drawer/ConditionRiskTab';
import {QrActionsTab} from './drawer/QrActionsTab';
import {WorkHistoryTab} from './drawer/WorkHistoryTab';

type DrawerTab = 'CONDITION' | 'HISTORY' | 'QR';

interface AssetDrawerProps {
  lang: Lang;
  role: UserRole;
  asset: Asset;
  aciBands?: readonly AciBandConfig[];
  isOnline: boolean;
  savingAci: boolean;
  onClose: () => void;
  onOverrideAci: (assetUid: string, nextAci: number, note: string) => Promise<void>;
  onNavigateToField: (assetUid: string) => void;
  onNavigateToCitizenCard: (qrToken: string) => void;
  onRunClearance: (asset: Asset) => void;
  onToast: (message: string, tone: 'info' | 'success' | 'warning' | 'error') => void;
}

export const AssetDrawer: React.FC<AssetDrawerProps> = ({
  lang,
  role,
  asset,
  aciBands,
  isOnline,
  savingAci,
  onClose,
  onOverrideAci,
  onNavigateToField,
  onNavigateToCitizenCard,
  onRunClearance,
  onToast,
}) => {
  const t = getDict(lang);
  const [activeTab, setActiveTab] = useState<DrawerTab>('CONDITION');
  const [copied, setCopied] = useState(false);

  const band = resolveConditionBand(asset.currentAci, aciBands);
  const vis = CONDITION_VISUALS[band];
  const dlp = getActiveDlpInfo(asset);

  const handleCopyUid = async () => {
    try {
      await navigator.clipboard.writeText(asset.uid);
    } catch {
      // Clipboard may be restricted in non-HTTPS contexts
    }
    setCopied(true);
    onToast(t.drawer.uidCopied, 'info');
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <aside
      aria-label={lang === 'ta' ? asset.nameTa : asset.nameEn}
      data-testid="gis-asset-drawer"
      className="w-full sm:w-[400px] h-full bg-white border-l border-[#E2E8F0] shadow-lg flex flex-col shrink-0 z-30"
    >
      {/* Header */}
      <div className="px-4 py-3.5 border-b border-[#E2E8F0] space-y-2.5">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-xs text-slate-500 flex items-center gap-1.5 flex-wrap">
              <span>{t.assetClasses[asset.assetClass]}</span>
              <span aria-hidden="true">·</span>
              <span>{lang === 'ta' ? asset.panchayatTa : asset.panchayatEn}</span>
            </div>
            <h2 className="mt-0.5 text-base font-bold text-slate-900 leading-snug">
              {lang === 'ta' ? asset.nameTa : asset.nameEn}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {lang === 'ta' ? asset.nameEn : asset.nameTa}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.app.close}
            className="w-8 h-8 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900 flex items-center justify-center shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center justify-between gap-3 pt-1">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="font-mono-tabular text-xs font-medium text-slate-700 truncate">
              {asset.uid}
            </span>
            <button
              type="button"
              onClick={handleCopyUid}
              aria-label={t.drawer.copyUid}
              className="p-1 rounded hover:bg-slate-100 text-slate-500 hover:text-[#0F4C5C] shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-[#15803D]" /> : <Copy className="w-3.5 h-3.5" />}
            </button>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold border ${vis.bgClass} ${vis.textClass} ${vis.borderClass}`}
            >
              {band === 'GOOD' ? (
                <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              {t.condition[band]}
            </span>
            <span className="text-2xl font-bold text-slate-900 tabular-nums leading-none">
              {asset.currentAci}
            </span>
          </div>
        </div>

        {dlp.isActive && dlp.workRecord && (
          <div className="p-2.5 rounded-lg bg-[#FEE2E2] border border-[#FCA5A5] flex items-start gap-2">
            <ShieldAlert className="w-4 h-4 text-[#B91C1C] mt-0.5 shrink-0" aria-hidden="true" />
            <div className="min-w-0 text-xs">
              <div className="font-semibold text-[#991B1B]">
                {t.drawer.dlpActiveTitle} · {dlp.remainingDays} {t.drawer.daysRemaining}
              </div>
              <div className="text-[#7F1D1D] mt-0.5 leading-snug">
                {dlp.workRecord.scheme} ({dlp.workRecord.contractor}) — {dlp.workRecord.dlpExpiryDate}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 3 Underline Tabs */}
      <div role="tablist" className="grid grid-cols-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-2">
        {(
          [
            {id: 'CONDITION', label: t.drawer.tabCondition},
            {id: 'HISTORY', label: t.drawer.tabHistory},
            {id: 'QR', label: t.drawer.tabQr},
          ] as const
        ).map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.id)}
              className={`py-2.5 px-2 text-xs font-semibold border-b-2 transition-colors truncate focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#0F4C5C] ${
                active
                  ? 'border-[#0F4C5C] text-[#0F4C5C] bg-white'
                  : 'border-transparent text-slate-600 hover:text-slate-900'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        {activeTab === 'CONDITION' && (
          <ConditionRiskTab
            lang={lang}
            role={role}
            asset={asset}
            isOnline={isOnline}
            savingAci={savingAci}
            onOverrideAci={onOverrideAci}
          />
        )}
        {activeTab === 'HISTORY' && <WorkHistoryTab lang={lang} asset={asset} />}
        {activeTab === 'QR' && (
          <QrActionsTab
            lang={lang}
            asset={asset}
            isOnline={isOnline}
            onNavigateToField={onNavigateToField}
            onNavigateToCitizenCard={onNavigateToCitizenCard}
            onRunClearance={onRunClearance}
          />
        )}
      </div>
    </aside>
  );
};
