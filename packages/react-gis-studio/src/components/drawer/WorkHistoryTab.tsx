import React from 'react';
import {getDict, type Asset, type Lang} from '@kkh25/shared-core';

interface WorkHistoryTabProps {
  lang: Lang;
  asset: Asset;
}

export const WorkHistoryTab: React.FC<WorkHistoryTabProps> = ({lang, asset}) => {
  const t = getDict(lang);

  if (asset.workHistory.length === 0) {
    return (
      <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-center text-xs text-slate-500">
        {t.drawer.workHistoryEmpty}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {asset.workHistory.map((work) => {
        const billLabel =
          work.billStatus === 'PAID'
            ? t.drawer.workBillPaid
            : work.billStatus === 'FINAL_BILL_PENDING'
              ? t.drawer.workBillPending
              : t.drawer.workBillPart;
        return (
          <div
            key={work.id}
            className="p-3.5 rounded-lg border border-[#E2E8F0] bg-white space-y-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-[#0F4C5C]">
                {work.scheme} · {work.year}
              </span>
              <span className="text-xs font-bold tabular-nums text-slate-900">
                ₹{work.costLakhs.toFixed(1)} {t.drawer.lakhsUnit}
              </span>
            </div>
            <div className="text-xs font-semibold text-slate-900 leading-snug">
              {lang === 'ta' ? work.titleTa : work.titleEn}
            </div>
            <div className="text-[11px] text-slate-600 space-y-1 pt-1 border-t border-slate-100">
              <div className="flex justify-between gap-2">
                <span className="text-slate-500">{t.drawer.workContractor}:</span>
                <span className="font-medium text-slate-800 text-right">{work.contractor}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-slate-500">{t.drawer.workDlpUntil}:</span>
                <span className="font-mono-tabular text-slate-800">
                  {work.dlpExpiryDate} ({work.dlpYears}y)
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-slate-500">{t.governance.colStatus}:</span>
                <span className="font-medium text-[#15803D]">{billLabel}</span>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
