import React from 'react';
import {AlertTriangle, CheckCircle2, ShieldAlert, WifiOff, X} from 'lucide-react';
import {
  getDict,
  type Asset,
  type ClearanceVerdict,
  type Lang,
  type SchemeCode,
  type SchemeMetadata,
} from '@kkh25/shared-core';

interface SpatialClearanceModalProps {
  lang: Lang;
  asset: Asset;
  schemes: SchemeMetadata[];
  isOnline: boolean;
  loading: boolean;
  error: string | null;
  verdict: ClearanceVerdict | null;
  proposedScheme: SchemeCode;
  onSchemeChange: (scheme: SchemeCode) => void;
  onClose: () => void;
}

export const SpatialClearanceModal: React.FC<SpatialClearanceModalProps> = ({
  lang,
  asset,
  schemes,
  isOnline,
  loading,
  error,
  verdict,
  proposedScheme,
  onSchemeChange,
  onClose,
}) => {
  const t = getDict(lang);

  const statusConfig =
    verdict?.status === 'RED_DLP_LOCKOUT'
      ? {
          bg: 'bg-[#FEE2E2]',
          border: 'border-[#FCA5A5]',
          text: 'text-[#B91C1C]',
          title: t.clearance.redTitle,
          directive: t.clearance.dlpDirective,
          Icon: ShieldAlert,
        }
      : verdict?.status === 'AMBER_DUPLICATE_RISK'
        ? {
            bg: 'bg-[#FEF9C3]',
            border: 'border-[#FDE047]',
            text: 'text-[#A16207]',
            title: t.clearance.amberTitle,
            directive: t.clearance.amberDirective,
            Icon: AlertTriangle,
          }
        : {
            bg: 'bg-[#DCFCE7]',
            border: 'border-[#BBF7D0]',
            text: 'text-[#15803D]',
            title: t.clearance.greenTitle,
            directive: t.clearance.greenDirective,
            Icon: CheckCircle2,
          };

  const StatusIcon = statusConfig.Icon;

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="clearance-modal-title"
      data-testid="spatial-clearance-modal"
    >
      <div className="w-full max-w-lg bg-white rounded-xl border border-[#E2E8F0] shadow-xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#E2E8F0] flex items-center justify-between gap-3">
          <h2 id="clearance-modal-title" className="text-sm font-bold text-slate-900">
            {t.clearance.title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.app.close}
            className="w-8 h-8 rounded-lg text-slate-500 hover:bg-slate-100 flex items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-sm font-bold text-slate-900">
                {lang === 'ta' ? asset.nameTa : asset.nameEn}
              </div>
              <div className="text-xs text-slate-500 font-mono-tabular mt-0.5">
                {asset.uid} · {lang === 'ta' ? asset.panchayatTa : asset.panchayatEn}
              </div>
            </div>
            {schemes.length > 0 && (
              <div className="shrink-0">
                <label htmlFor="clearance-scheme-select" className="sr-only">
                  {t.clearance.proposedScheme}
                </label>
                <select
                  id="clearance-scheme-select"
                  value={proposedScheme}
                  onChange={(e) => onSchemeChange(e.target.value)}
                  className="h-8 px-2 text-xs font-semibold bg-[#F8FAFC] border border-[#CBD5E1] rounded-lg text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]"
                >
                  {schemes.map((sc) => (
                    <option key={sc.code} value={sc.code}>
                      {lang === 'ta' ? sc.nameTa : sc.nameEn}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {!isOnline ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 flex items-start gap-2.5">
              <WifiOff className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{t.clearance.offlineBlocked}</span>
            </div>
          ) : loading ? (
            <div className="space-y-2.5" aria-busy="true">
              <p className="text-xs text-slate-500">{t.clearance.checking}</p>
              <div className="h-20 rounded-xl bg-slate-100 animate-pulse" />
              <div className="h-20 rounded-lg bg-slate-100 animate-pulse" />
            </div>
          ) : error ? (
            <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-800">
              {error}
            </div>
          ) : verdict ? (
            <>
              <div className={`p-4 rounded-xl border ${statusConfig.bg} ${statusConfig.border} space-y-2`}>
                <div className={`flex items-center gap-2 text-sm font-bold ${statusConfig.text}`}>
                  <StatusIcon className="w-5 h-5 shrink-0" aria-hidden="true" />
                  <span>{statusConfig.title}</span>
                </div>
                <p className="text-xs text-slate-800 leading-relaxed">
                  {lang === 'ta' ? verdict.reasonTa : verdict.reasonEn}
                </p>
              </div>

              {verdict.conflictingWork && (
                <div className="grid grid-cols-2 gap-3 text-xs bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-3.5">
                  <div>
                    <div className="text-slate-500">{t.clearance.conflictingScheme}</div>
                    <div className="font-semibold text-slate-900 mt-0.5">
                      {verdict.conflictingWork.scheme} ({verdict.conflictingWork.year})
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">{t.clearance.contractorLabel}</div>
                    <div className="font-semibold text-slate-900 mt-0.5">
                      {verdict.conflictingWork.contractor}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">{t.clearance.remainingDlp}</div>
                    <div className="font-bold tabular-nums text-[#B91C1C] mt-0.5">
                      {verdict.remainingDlpDays} {t.drawer.daysRemaining}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">{t.clearance.savingsLabel}</div>
                    <div className="font-bold tabular-nums text-[#15803D] mt-0.5">
                      ₹{verdict.potentialSavingsLakhs.toFixed(1)} {t.drawer.lakhsUnit}
                    </div>
                  </div>
                </div>
              )}

              <div className="text-xs text-slate-700 bg-slate-50 border border-[#E2E8F0] rounded-lg px-3.5 py-2.5">
                {statusConfig.directive}
              </div>
            </>
          ) : null}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-[#0F4C5C] hover:bg-[#0B3945] text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              {t.clearance.checkAnother}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
