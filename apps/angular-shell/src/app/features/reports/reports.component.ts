import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import {ActivatedRoute} from '@angular/router';
import {formatProblemMessage, type Asset} from '@kkh25/shared-core';
import {ApiService} from '../../core/api.service';
import {BootstrapService} from '../../core/bootstrap.service';
import {LanguageService} from '../../core/language.service';
import {OfflineDbService} from '../../core/offline-db.service';
import {ToastService} from '../../core/toast.service';
import {AiAgentsSecurityTabComponent} from './components/ai-agents-security-tab.component';
import {DrdaEcosystemTabComponent} from './components/drda-ecosystem-tab.component';
import {GramSabhaLedgerComponent} from './components/gram-sabha-ledger.component';
import {QrPlateSheetComponent} from './components/qr-plate-sheet.component';

type ReportsTab = 'GRAM_SABHA' | 'QR_PLATES' | 'INTEROP' | 'AGENTS_SECURITY';

@Component({
  selector: 'kkh-reports',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    GramSabhaLedgerComponent,
    QrPlateSheetComponent,
    DrdaEcosystemTabComponent,
    AiAgentsSecurityTabComponent,
  ],
  template: `
    <div class="mx-auto max-w-6xl space-y-4 px-4 pb-24 pt-5 lg:pb-12">
      <header class="no-print space-y-3">
        <div>
          <h1 class="text-xl font-bold text-slate-900">{{ langSvc.dict().reports.title }}</h1>
          <p class="mt-0.5 text-xs text-slate-500">{{ langSvc.dict().reports.subtitle }}</p>
        </div>

        <div
          role="tablist"
          class="flex flex-wrap gap-1.5 rounded-xl border border-slate-200 bg-white p-1.5 shadow-xs"
        >
          @for (tab of tabs; track tab) {
            <button
              type="button"
              role="tab"
              [attr.aria-selected]="activeTab() === tab"
              (click)="activeTab.set(tab)"
              [class]="
                activeTab() === tab
                  ? 'bg-[#0F4C5C] text-white shadow-xs'
                  : 'text-slate-700 hover:bg-slate-100'
              "
              class="rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              {{ tabLabel(tab) }}
            </button>
          }
        </div>
      </header>

      @switch (activeTab()) {
        @case ('GRAM_SABHA') {
          <kkh-gram-sabha-ledger [assets]="assets()" [loading]="loadingAssets()" />
        }
        @case ('QR_PLATES') {
          <kkh-qr-plate-sheet [assets]="assets()" />
        }
        @case ('INTEROP') {
          <kkh-drda-ecosystem-tab (assetsImported)="loadAssets()" />
        }
        @case ('AGENTS_SECURITY') {
          <kkh-ai-agents-security-tab />
        }
      }
    </div>
  `,
})
export class ReportsComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  private readonly apiSvc = inject(ApiService);
  private readonly bootstrapSvc = inject(BootstrapService);
  private readonly offlineDb = inject(OfflineDbService);
  private readonly toastSvc = inject(ToastService);
  private readonly route = inject(ActivatedRoute);

  readonly tabs: readonly ReportsTab[] = [
    'GRAM_SABHA',
    'QR_PLATES',
    'INTEROP',
    'AGENTS_SECURITY',
  ];

  readonly activeTab = signal<ReportsTab>('GRAM_SABHA');
  readonly assets = signal<Asset[]>([]);
  readonly loadingAssets = signal<boolean>(true);

  ngOnInit(): void {
    this.route.queryParamMap.subscribe((params) => {
      const requested = params.get('tab') as ReportsTab | null;
      if (requested && this.tabs.includes(requested)) {
        this.activeTab.set(requested);
      }
    });
    void this.loadAssets();
  }

  async loadAssets(): Promise<void> {
    this.loadingAssets.set(true);
    if (!this.bootstrapSvc.isOnline()) {
      this.assets.set(await this.offlineDb.listCachedAssets());
      this.loadingAssets.set(false);
      return;
    }

    try {
      const list = await this.apiSvc.client.listAssets();
      this.assets.set(list);
      await this.offlineDb.replaceCachedAssets(list);
    } catch (err) {
      this.assets.set(await this.offlineDb.listCachedAssets());
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.loadingAssets.set(false);
    }
  }

  tabLabel(tab: ReportsTab): string {
    const r = this.langSvc.dict().reports;
    switch (tab) {
      case 'GRAM_SABHA':
        return r.tabGramSabha;
      case 'QR_PLATES':
        return r.tabQrPlates;
      case 'INTEROP':
        return r.tabInterop;
      case 'AGENTS_SECURITY':
        return r.tabAgentsSecurity;
    }
  }
}
