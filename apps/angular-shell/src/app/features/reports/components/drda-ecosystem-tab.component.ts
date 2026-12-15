import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  inject,
  output,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {
  formatProblemMessage,
  type ContractorDurabilityRecord,
  type HabitationGapRecord,
  type Kkh36WebhookResponse,
} from '@kkh25/shared-core';
import {ApiService} from '../../../core/api.service';
import {BootstrapService} from '../../../core/bootstrap.service';
import {LanguageService} from '../../../core/language.service';
import {ToastService} from '../../../core/toast.service';

@Component({
  selector: 'kkh-drda-ecosystem-tab',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <div class="space-y-5">
      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <!-- KKH-18 Live GeoJSON Importer -->
        <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          <div>
            <h2 class="text-sm font-bold text-slate-900">{{ langSvc.dict().reports.kkh18Title }}</h2>
            <p class="mt-0.5 text-xs text-slate-500">{{ langSvc.dict().reports.kkh18Desc }}</p>
          </div>

          <label
            class="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center hover:border-[#0F4C5C] hover:bg-[#EEF6F8]/40 transition-colors"
          >
            <span class="text-xs font-semibold text-[#0F4C5C]">
              {{ importingKkh18() ? langSvc.dict().app.loading : langSvc.dict().reports.kkh18DropText }}
            </span>
            <input
              type="file"
              accept=".geojson,application/geo+json,application/json"
              [disabled]="!bootstrapSvc.isOnline() || importingKkh18()"
              (change)="onGeoJsonSelected($event)"
              class="sr-only"
            />
          </label>
        </section>

        <!-- KKH-36 Live WhatsApp Tamil Webhook -->
        <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          <div>
            <h2 class="text-sm font-bold text-slate-900">{{ langSvc.dict().reports.kkh36Title }}</h2>
            <p class="mt-0.5 text-xs text-slate-500">{{ langSvc.dict().reports.kkh36Desc }}</p>
          </div>

          <form (ngSubmit)="submitWhatsappLog()" class="space-y-2.5">
            <input
              type="text"
              name="waAssetUid"
              [(ngModel)]="waAssetUid"
              [placeholder]="langSvc.dict().reports.kkh36AssetPlaceholder"
              class="h-9 w-full rounded-lg border border-slate-300 px-3 text-xs text-slate-900 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
            />
            <textarea
              name="waMessageTa"
              rows="2"
              [(ngModel)]="waMessageTa"
              [placeholder]="langSvc.dict().reports.kkh36MessagePlaceholder"
              class="w-full rounded-lg border border-slate-300 p-2.5 text-xs text-slate-900 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
            ></textarea>
            <button
              type="submit"
              [disabled]="!bootstrapSvc.isOnline() || sendingWa()"
              class="h-9 rounded-lg bg-[#0F4C5C] px-4 text-xs font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-300"
            >
              {{ langSvc.dict().reports.kkh36SubmitBtn }}
            </button>
          </form>

          @if (lastWebhookRes(); as res) {
            <p class="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 font-mono-tabular text-[11px] text-emerald-800">
              {{ res.logId }} · {{ res.assetUid }} · {{ res.status }}
            </p>
          }
        </section>
      </div>

      <!-- KKH-24 Habitation Infrastructure Gaps -->
      <section class="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
        <div class="border-b border-slate-200 px-4 py-3">
          <h2 class="text-sm font-bold text-slate-900">{{ langSvc.dict().reports.kkh24Title }}</h2>
        </div>
        @if (loadingTables()) {
          <div class="space-y-2 p-4" aria-busy="true">
            <div class="h-9 animate-pulse rounded bg-slate-100"></div>
            <div class="h-9 animate-pulse rounded bg-slate-100"></div>
          </div>
        } @else if (gaps().length === 0) {
          <p class="p-5 text-center text-xs text-slate-500">
            {{ langSvc.dict().reports.emptyInterop }}
          </p>
        } @else {
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead class="bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <tr>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colHabitation }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colPopulation }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colMissing }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colGapDist }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colSeverity }}</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-200">
                @for (g of gaps(); track g.id) {
                  <tr>
                    <td class="px-4 py-2.5 font-semibold text-slate-900">
                      {{ langSvc.lang() === 'ta' ? g.habitationTa : g.habitationEn }}
                      <span class="block text-[11px] font-normal text-slate-500">
                        {{ langSvc.lang() === 'ta' ? g.blockTa : g.blockEn }}
                      </span>
                    </td>
                    <td class="px-4 py-2.5 font-mono-tabular">{{ g.population }}</td>
                    <td class="px-4 py-2.5">{{ langSvc.dict().assetClasses[g.missingClass] }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular">{{ g.distanceToNearestMeters }} m</td>
                    <td class="px-4 py-2.5 font-semibold">{{ g.gapSeverity }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <!-- KKH-27 Contractor Durability Ledger -->
      <section class="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
        <div class="border-b border-slate-200 px-4 py-3">
          <h2 class="text-sm font-bold text-slate-900">{{ langSvc.dict().reports.kkh27Title }}</h2>
        </div>
        @if (loadingTables()) {
          <div class="space-y-2 p-4" aria-busy="true">
            <div class="h-9 animate-pulse rounded bg-slate-100"></div>
            <div class="h-9 animate-pulse rounded bg-slate-100"></div>
          </div>
        } @else if (contractors().length === 0) {
          <p class="p-5 text-center text-xs text-slate-500">
            {{ langSvc.dict().reports.emptyInterop }}
          </p>
        } @else {
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead class="bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <tr>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colContractor }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colWorks }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colAvgAci }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colBreaches }}</th>
                  <th class="px-4 py-2.5">{{ langSvc.dict().reports.colGrade }}</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-200">
                @for (c of contractors(); track c.contractorId) {
                  <tr>
                    <td class="px-4 py-2.5 font-semibold text-slate-900">{{ c.contractorName }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular">{{ c.worksCompleted }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular font-bold">{{ c.avgAciAfter24Months }}</td>
                    <td class="px-4 py-2.5 font-mono-tabular text-red-700">{{ c.dlpBreaches }}</td>
                    <td class="px-4 py-2.5 font-bold">{{ c.durabilityGrade }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class DrdaEcosystemTabComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  readonly bootstrapSvc = inject(BootstrapService);
  private readonly apiSvc = inject(ApiService);
  private readonly toastSvc = inject(ToastService);

  readonly assetsImported = output<void>();

  readonly loadingTables = signal<boolean>(true);
  readonly importingKkh18 = signal<boolean>(false);
  readonly sendingWa = signal<boolean>(false);
  readonly gaps = signal<HabitationGapRecord[]>([]);
  readonly contractors = signal<ContractorDurabilityRecord[]>([]);
  readonly lastWebhookRes = signal<Kkh36WebhookResponse | null>(null);

  waAssetUid = '';
  waMessageTa = '';

  ngOnInit(): void {
    void this.loadInteropTables();
  }

  private async loadInteropTables(): Promise<void> {
    if (!this.bootstrapSvc.isOnline()) {
      this.loadingTables.set(false);
      return;
    }
    this.loadingTables.set(true);
    try {
      const [g, c] = await Promise.all([
        this.apiSvc.client.listKkh24HabitationGaps(),
        this.apiSvc.client.listKkh27ContractorDurability(),
      ]);
      this.gaps.set(g);
      this.contractors.set(c);
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.loadingTables.set(false);
    }
  }

  async onGeoJsonSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    this.importingKkh18.set(true);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      await this.apiSvc.client.importKkh18Survey(parsed);
      this.toastSvc.push(this.langSvc.dict().reports.kkh18ImportedToast, 'success');
      this.assetsImported.emit();
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.importingKkh18.set(false);
      input.value = '';
    }
  }

  async submitWhatsappLog(): Promise<void> {
    const assetUid = this.waAssetUid.trim();
    const messageTa = this.waMessageTa.trim();
    if (!assetUid || !messageTa) return;

    this.sendingWa.set(true);
    try {
      const res = await this.apiSvc.client.submitKkh36WhatsappWebhook({assetUid, messageTa});
      this.lastWebhookRes.set(res);
      this.waMessageTa = '';
      this.toastSvc.push(this.langSvc.dict().reports.kkh36SuccessToast, 'success');
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.sendingWa.set(false);
    }
  }
}
