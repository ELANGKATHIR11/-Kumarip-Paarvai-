import {
  ChangeDetectionStrategy,
  Component,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import type {Asset} from '@kkh25/shared-core';
import * as QRCode from 'qrcode';
import {LanguageService} from '../../../core/language.service';

@Component({
  selector: 'kkh-qr-plate-sheet',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="space-y-4">
      <div class="no-print flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <p class="text-xs text-slate-600">{{ langSvc.dict().reports.qrSheetHint }}</p>
        <button
          type="button"
          [disabled]="assets().length === 0"
          (click)="printSheet()"
          class="h-9 rounded-lg bg-[#0F4C5C] px-4 text-xs font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-300"
        >
          {{ langSvc.dict().reports.printQrSheet }}
        </button>
      </div>

      @if (assets().length === 0) {
        <div class="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          {{ langSvc.dict().reports.emptyLedger }}
        </div>
      } @else {
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          @for (asset of assets(); track asset.uid) {
            <article class="flex items-center gap-3 rounded-xl border-2 border-[#0F4C5C] bg-white p-3.5 break-inside-avoid">
              @if (qrMap()[asset.uid]; as dataUrl) {
                <img
                  [src]="dataUrl"
                  [alt]="asset.uid"
                  class="h-24 w-24 shrink-0 rounded border border-slate-200"
                />
              } @else {
                <div class="h-24 w-24 shrink-0 animate-pulse rounded bg-slate-100"></div>
              }
              <div class="min-w-0 flex-1 space-y-1">
                <p class="text-[10px] font-bold uppercase tracking-wide text-[#0F4C5C]">
                  {{ langSvc.dict().app.shortTitle }}
                </p>
                <p class="line-clamp-2 text-xs font-bold text-slate-900">
                  {{ langSvc.lang() === 'ta' ? asset.nameTa : asset.nameEn }}
                </p>
                <p class="font-mono-tabular text-[11px] font-semibold text-slate-700">
                  {{ asset.uid }}
                </p>
                <p class="text-[10px] text-slate-500">
                  {{ langSvc.dict().reports.scanToVerify }} · {{ asset.qrToken }}
                </p>
              </div>
            </article>
          }
        </div>
      }
    </section>
  `,
})
export class QrPlateSheetComponent {
  readonly langSvc = inject(LanguageService);
  readonly assets = input.required<Asset[]>();
  readonly qrMap = signal<Record<string, string>>({});

  constructor() {
    effect(() => {
      const list = this.assets();
      void this.generateCodes(list);
    });
  }

  private async generateCodes(list: Asset[]): Promise<void> {
    const origin = typeof window !== 'undefined' ? window.location.origin : '';
    const next: Record<string, string> = {};
    for (const asset of list) {
      try {
        next[asset.uid] = await QRCode.toDataURL(`${origin}/asset/${asset.qrToken}`, {
          width: 144,
          margin: 1,
          color: {dark: '#0F4C5C', light: '#FFFFFF'},
        });
      } catch {
        // Skip failed QR
      }
    }
    this.qrMap.set(next);
  }

  printSheet(): void {
    window.print();
  }
}
