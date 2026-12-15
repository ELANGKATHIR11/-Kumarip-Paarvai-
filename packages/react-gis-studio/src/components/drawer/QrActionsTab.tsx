import React, {useEffect, useState} from 'react';
import QRCode from 'qrcode';
import {ClipboardCheck, ExternalLink, QrCode, ShieldAlert} from 'lucide-react';
import {getDict, type Asset, type Lang} from '@kkh25/shared-core';

interface QrActionsTabProps {
  lang: Lang;
  asset: Asset;
  isOnline: boolean;
  onNavigateToField: (assetUid: string) => void;
  onNavigateToCitizenCard: (qrToken: string) => void;
  onRunClearance: (asset: Asset) => void;
}

export const QrActionsTab: React.FC<QrActionsTabProps> = ({
  lang,
  asset,
  isOnline,
  onNavigateToField,
  onNavigateToCitizenCard,
  onRunClearance,
}) => {
  const t = getDict(lang);
  const [qrDataUrl, setQrDataUrl] = useState<string>('');

  useEffect(() => {
    let cancelled = false;
    const origin = typeof window !== 'undefined' ? window.location.origin : '';
    const targetUrl = origin ? `${origin}/asset/${asset.qrToken}` : `/asset/${asset.qrToken}`;
    QRCode.toDataURL(targetUrl, {
      width: 196,
      margin: 1,
      color: {dark: '#0F4C5C', light: '#FFFFFF'},
    })
      .then((url) => {
        if (!cancelled) setQrDataUrl(url);
      })
      .catch(() => {
        if (!cancelled) setQrDataUrl('');
      });
    return () => {
      cancelled = true;
    };
  }, [asset.qrToken]);

  return (
    <div className="space-y-4">
      <div className="p-4 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] flex flex-col items-center text-center space-y-3">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[#0F4C5C]">
          <QrCode className="w-4 h-4" aria-hidden="true" />
          <span>{t.drawer.qrHeading}</span>
        </div>
        {qrDataUrl ? (
          <img
            src={qrDataUrl}
            alt={`QR ${asset.qrToken}`}
            className="w-44 h-44 rounded-lg border border-[#E2E8F0] bg-white p-2"
          />
        ) : (
          <div className="w-44 h-44 rounded-lg border border-[#E2E8F0] bg-white flex items-center justify-center text-xs text-slate-400">
            {asset.qrToken}
          </div>
        )}
        <div className="font-mono-tabular text-xs font-semibold text-slate-800">
          {asset.qrToken} · {asset.uid}
        </div>
        <p className="text-xs text-slate-600 leading-relaxed">{t.drawer.qrSubtext}</p>
      </div>

      <div className="space-y-2">
        <button
          type="button"
          onClick={() => onNavigateToField(asset.uid)}
          className="w-full min-h-[42px] px-4 py-2 rounded-lg text-xs font-semibold bg-[#0F4C5C] hover:bg-[#0B3945] text-white flex items-center justify-center gap-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <ClipboardCheck className="w-4 h-4" aria-hidden="true" />
          {t.drawer.openFieldBtn}
        </button>

        <button
          type="button"
          onClick={() => onNavigateToCitizenCard(asset.qrToken)}
          className="w-full min-h-[42px] px-4 py-2 rounded-lg text-xs font-semibold bg-[#EEF6F8] hover:bg-[#DCEEF2] text-[#0F4C5C] border border-[#0F4C5C]/20 flex items-center justify-center gap-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <ExternalLink className="w-4 h-4" aria-hidden="true" />
          {t.drawer.openCitizenBtn}
        </button>

        <button
          type="button"
          disabled={!isOnline}
          onClick={() => onRunClearance(asset)}
          className="w-full min-h-[42px] px-4 py-2 rounded-lg text-xs font-semibold bg-white hover:bg-slate-50 disabled:opacity-50 text-slate-800 border border-[#CBD5E1] flex items-center justify-center gap-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <ShieldAlert className="w-4 h-4 text-[#B91C1C]" aria-hidden="true" />
          {t.drawer.runClearanceBtn}
        </button>
      </div>
    </div>
  );
};
