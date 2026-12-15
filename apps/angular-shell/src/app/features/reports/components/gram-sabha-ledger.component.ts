import {
  ChangeDetectionStrategy,
  Component,
  inject,
  input,
  signal,
} from '@angular/core';
import {
  formatProblemMessage,
  getActiveDlpInfo,
  getTotalAssetSpendLakhs,
  resolveConditionBand,
  type AciBandConfig,
  type Asset,
} from '@kkh25/shared-core';
import {ApiService} from '../../../core/api.service';
import {BootstrapService} from '../../../core/bootstrap.service';
import {LanguageService} from '../../../core/language.service';
import {ToastService} from '../../../core/toast.service';

@Component({
  selector: 'kkh-gram-sabha-ledger',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
      <div class="no-print flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <h2 class="text-sm font-bold text-slate-900">
          {{ langSvc.dict().reports.ledgerHeading }}
        </h2>
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            (click)="printLedger()"
            class="h-8 rounded-lg border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {{ langSvc.dict().reports.printLedger }}
          </button>
          <button
            type="button"
            [disabled]="!bootstrapSvc.isOnline() || downloading()"
            (click)="downloadGramSabhaPdf()"
            class="h-8 rounded-lg bg-[#0F4C5C] px-3 text-xs font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-300"
          >
            {{ langSvc.dict().reports.downloadPdf }}
          </button>
          <button
            type="button"
            [disabled]="!bootstrapSvc.isOnline() || downloading()"
            (click)="downloadSastaPack('csv')"
            class="h-8 rounded-lg border border-[#0F4C5C] bg-[#EEF6F8] px-3 text-xs font-semibold text-[#0F4C5C] hover:bg-[#0F4C5C] hover:text-white disabled:opacity-50"
          >
            {{ langSvc.dict().reports.exportCsv }}
          </button>
          <button
            type="button"
            [disabled]="!bootstrapSvc.isOnline() || downloading()"
            (click)="downloadSastaPack('json')"
            class="h-8 rounded-lg border border-[#0F4C5C] bg-white px-3 text-xs font-semibold text-[#0F4C5C] hover:bg-[#EEF6F8] disabled:opacity-50"
          >
            {{ langSvc.dict().reports.exportJson }}
          </button>
        </div>
      </div>

      @if (loading()) {
        <div class="space-y-2 p-4" aria-busy="true">
          <div class="h-10 animate-pulse rounded bg-slate-100"></div>
          <div class="h-10 animate-pulse rounded bg-slate-100"></div>
          <div class="h-10 animate-pulse rounded bg-slate-100"></div>
        </div>
      } @else if (assets().length === 0) {
        <p class="p-6 text-center text-xs text-slate-500">
          {{ langSvc.dict().reports.emptyLedger }}
        </p>
      } @else {
        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead class="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              <tr>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colUid }}</th>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colAsset }}</th>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colBlock }}</th>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colAci }}</th>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colSpend }}</th>
                <th class="px-4 py-2.5">{{ langSvc.dict().reports.colDlp }}</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-200 bg-white">
              @for (asset of assets(); track asset.uid) {
                <tr class="hover:bg-slate-50/70">
                  <td class="whitespace-nowrap px-4 py-2.5 font-mono-tabular font-medium text-[#0F4C5C]">
                    {{ asset.uid }}
                  </td>
                  <td class="px-4 py-2.5">
                    <div class="font-semibold text-slate-900">
                      {{ langSvc.lang() === 'ta' ? asset.nameTa : asset.nameEn }}
                    </div>
                    <div class="text-[11px] text-slate-500">
                      {{ langSvc.dict().assetClasses[asset.assetClass] }}
                    </div>
                  </td>
                  <td class="px-4 py-2.5 text-slate-700">
                    {{ langSvc.lang() === 'ta' ? asset.blockTa : asset.blockEn }} /
                    {{ langSvc.lang() === 'ta' ? asset.panchayatTa : asset.panchayatEn }}
                  </td>
                  <td class="whitespace-nowrap px-4 py-2.5 font-mono-tabular font-bold text-slate-900">
                    {{ asset.currentAci }} ({{ bandLabel(asset.currentAci) }})
                  </td>
                  <td class="whitespace-nowrap px-4 py-2.5 font-mono-tabular text-slate-800">
                    ₹{{ totalSpend(asset) }}L
                  </td>
                  <td class="whitespace-nowrap px-4 py-2.5">
                    @if (activeDlpDays(asset) > 0) {
                      <span class="rounded bg-red-50 px-2 py-0.5 text-[11px] font-semibold text-red-700 border border-red-200">
                        {{ activeDlpDays(asset) }} {{ langSvc.dict().drawer.daysRemaining }}
                      </span>
                    } @else {
                      <span class="text-slate-500">—</span>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
})
export class GramSabhaLedgerComponent {
  readonly langSvc = inject(LanguageService);
  readonly bootstrapSvc = inject(BootstrapService);
  private readonly apiSvc = inject(ApiService);
  private readonly toastSvc = inject(ToastService);

  readonly assets = input.required<Asset[]>();
  readonly loading = input<boolean>(false);
  readonly downloading = signal<boolean>(false);

  bandLabel(aci: number): string {
    const bands: readonly AciBandConfig[] | undefined = this.bootstrapSvc.config()?.aciBands;
    const band = resolveConditionBand(aci, bands);
    return this.langSvc.dict().condition[band];
  }

  totalSpend(asset: Asset): number {
    return getTotalAssetSpendLakhs(asset);
  }

  activeDlpDays(asset: Asset): number {
    return getActiveDlpInfo(asset).remainingDays;
  }

  printLedger(): void {
    window.print();
  }

  async downloadGramSabhaPdf(): Promise<void> {
    this.downloading.set(true);
    try {
      const blob = await this.apiSvc.client.exportGramSabhaPdf();
      this.triggerBlobDownload(blob, 'gram-sabha-ledger.pdf');
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.downloading.set(false);
    }
  }

  async downloadSastaPack(format: 'csv' | 'json'): Promise<void> {
    this.downloading.set(true);
    try {
      const blob = await this.apiSvc.client.exportSastaAuditPack(format);
      this.triggerBlobDownload(blob, `sasta-audit-pack.${format}`);
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.downloading.set(false);
    }
  }

  private triggerBlobDownload(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }
}
