import {
  ChangeDetectionStrategy,
  Component,
  HostListener,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {ActivatedRoute, Router} from '@angular/router';
import {
  formatProblemMessage,
  getActiveDlpInfo,
  getTotalAssetSpendLakhs,
  resolveConditionBand,
  sanitizeMediaUrl,
  type Asset,
  type CitizenReport,
  type ConditionBand,
} from '@kkh25/shared-core';
import {ApiService} from '../../core/api.service';
import {EdgeMediaService} from '../../core/edge-media.service';
import {LanguageService} from '../../core/language.service';
import {ToastService} from '../../core/toast.service';

@Component({
  selector: 'kkh-citizen-qr',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <div class="mx-auto max-w-2xl px-4 pb-24 pt-5 lg:pb-12">
      <!-- Official Public Transparency Header -->
      <div class="mb-4 rounded-xl border border-[#0F4C5C]/20 bg-[#EEF6F8] px-4 py-3 text-center">
        <p class="text-[11px] font-semibold uppercase tracking-wide text-[#0F4C5C]">
          {{ govtBanner() }}
        </p>
        <h1 class="mt-0.5 text-lg font-bold text-slate-900">
          {{ langSvc.dict().citizen.title }}
        </h1>
        <p class="text-xs text-slate-600">
          {{ langSvc.dict().citizen.subtitle }}
        </p>
      </div>

      <!-- Direct QR Token Lookup Bar (Public, Login-Free) -->
      <form (ngSubmit)="lookupToken()" class="mb-4 flex gap-2">
        <label for="public-qr-lookup" class="sr-only">
          {{ langSvc.dict().citizen.lookupLabel }}
        </label>
        <input
          id="public-qr-lookup"
          name="lookupInput"
          type="text"
          [(ngModel)]="lookupInput"
          [placeholder]="langSvc.dict().citizen.lookupPlaceholder"
          class="h-10 flex-1 rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
        />
        <button
          type="submit"
          class="h-10 rounded-lg bg-[#0F4C5C] px-4 text-xs font-semibold text-white hover:bg-[#0B3945] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          {{ langSvc.dict().citizen.lookupBtn }}
        </button>
      </form>

      @if (loading()) {
        <div class="space-y-3 rounded-xl border border-slate-200 bg-white p-5" aria-busy="true">
          <div class="h-48 w-full animate-pulse rounded-lg bg-slate-100"></div>
          <div class="h-6 w-2/3 animate-pulse rounded bg-slate-100"></div>
          <div class="grid grid-cols-2 gap-3">
            <div class="h-16 animate-pulse rounded-lg bg-slate-100"></div>
            <div class="h-16 animate-pulse rounded-lg bg-slate-100"></div>
          </div>
        </div>
      } @else if (asset(); as a) {
        <article class="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
          <!-- Photo or Lightweight Inline SVG Fallback -->
          <div class="relative aspect-[16/9] w-full bg-slate-100">
            @if (safePhotoUrl(); as photoSrc) {
              <img
                [src]="photoSrc"
                [alt]="langSvc.lang() === 'ta' ? a.nameTa : a.nameEn"
                class="h-full w-full object-cover"
              />
            } @else {
              <div class="flex h-full w-full flex-col items-center justify-center gap-2 text-slate-400">
                <svg viewBox="0 0 24 24" class="h-10 w-10" fill="none" stroke="currentColor" stroke-width="1.5">
                  <rect x="3" y="5" width="18" height="14" rx="2" />
                  <circle cx="8.5" cy="10.5" r="1.5" />
                  <path d="M21 15l-5-5L5 19" />
                </svg>
                <span class="text-xs font-medium text-slate-500">
                  {{ langSvc.dict().drawer.noPhotoYet }}
                </span>
              </div>
            }
            <div class="absolute right-3 top-3">
              <span
                [class]="conditionBadgeClass(band())"
                class="rounded-md px-3 py-1 text-xs font-bold shadow-xs"
              >
                {{ langSvc.dict().condition[band()] }} · ACI {{ a.currentAci }}
              </span>
            </div>
          </div>

          <div class="p-5">
            <div class="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span class="font-mono-tabular font-semibold text-[#0F4C5C]">{{ a.uid }}</span>
              <span>·</span>
              <span>{{ langSvc.dict().assetClasses[a.assetClass] }}</span>
              <span>·</span>
              <span>{{ langSvc.lang() === 'ta' ? a.panchayatTa : a.panchayatEn }}</span>
            </div>

            <h2 class="mt-1 text-xl font-bold text-slate-900">
              {{ langSvc.lang() === 'ta' ? a.nameTa : a.nameEn }}
            </h2>
            <p class="text-sm text-slate-600">
              {{ langSvc.lang() === 'ta' ? a.nameEn : a.nameTa }}
            </p>

            <!-- 4-Card Public Transparency Summary -->
            <div class="mt-4 grid grid-cols-2 gap-3">
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p class="text-[11px] font-medium text-slate-500">
                  {{ langSvc.dict().citizen.lastScheme }}
                </p>
                <p class="mt-1 text-sm font-bold text-slate-900">
                  {{ latestWork()?.scheme ?? '—' }}
                  @if (latestWork()) {
                    <span class="font-mono-tabular text-xs font-normal text-slate-500">
                      ({{ latestWork()!.year }})
                    </span>
                  }
                </p>
              </div>

              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p class="text-[11px] font-medium text-slate-500">
                  {{ langSvc.dict().citizen.totalSpend }}
                </p>
                <p class="mt-1 font-mono-tabular text-sm font-bold text-[#0F4C5C]">
                  ₹{{ totalSpendLakhs() }} {{ langSvc.dict().drawer.lakhsUnit }}
                </p>
              </div>

              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p class="text-[11px] font-medium text-slate-500">
                  {{ langSvc.dict().citizen.contractor }}
                </p>
                <p class="mt-1 truncate text-xs font-semibold text-slate-900">
                  {{ latestWork()?.contractor ?? '—' }}
                </p>
              </div>

              <div
                class="rounded-lg border p-3"
                [class]="
                  dlpInfo()?.isActive
                    ? 'border-red-200 bg-red-50'
                    : 'border-emerald-200 bg-emerald-50'
                "
              >
                <p class="text-[11px] font-medium text-slate-600">
                  {{ langSvc.dict().citizen.warrantyStatus }}
                </p>
                @if (dlpInfo()?.isActive) {
                  <p class="mt-1 text-xs font-bold text-red-700">
                    {{ langSvc.dict().citizen.underWarranty }} ({{ dlpInfo()!.remainingDays }}
                    {{ langSvc.dict().drawer.daysRemaining }})
                  </p>
                } @else {
                  <p class="mt-1 text-xs font-bold text-emerald-700">
                    {{ langSvc.dict().citizen.warrantyExpired }}
                  </p>
                }
              </div>
            </div>

            <div class="mt-5">
              <button
                type="button"
                data-testid="citizen-report-btn"
                (click)="openReportModal()"
                class="w-full rounded-lg bg-[#0F4C5C] px-4 py-3 text-sm font-semibold text-white transition-colors hover:bg-[#0B3945] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#0F4C5C]"
              >
                {{ langSvc.dict().citizen.reportBtn }}
              </button>
            </div>
          </div>
        </article>

        <!-- Recent Citizen Reports -->
        <section class="mt-5 rounded-xl border border-slate-200 bg-white p-4">
          <h3 class="text-sm font-semibold text-slate-900">
            {{ langSvc.dict().citizen.recentReports }} ({{ recentReports().length }})
          </h3>
          @if (recentReports().length === 0) {
            <p class="mt-2 text-xs text-slate-500">{{ langSvc.dict().citizen.noReportsYet }}</p>
          } @else {
            <div class="mt-3 space-y-2.5">
              @for (rep of recentReports(); track rep.id) {
                <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-mono-tabular font-semibold text-[#0F4C5C]">
                      {{ rep.trackingId }}
                    </span>
                    <span class="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 border border-slate-200">
                      {{ rep.issueType }}
                    </span>
                  </div>
                  <p class="mt-1 text-slate-800">{{ rep.description }}</p>
                </div>
              }
            </div>
          }
        </section>
      } @else {
        <!-- Honest Empty / Backend Unavailable Card -->
        <div
          class="rounded-xl border border-slate-200 bg-white p-8 text-center"
          data-testid="citizen-empty-card"
        >
          <p class="text-base font-bold text-slate-900">
            {{ langSvc.dict().citizen.notFoundTitle }}
          </p>
          <p class="mt-1.5 text-xs leading-relaxed text-slate-600">
            {{ errorMessage() || langSvc.dict().citizen.notFoundDesc }}
          </p>
        </div>
      }
    </div>

    <!-- Citizen Grievance Modal (Escape key supported) -->
    @if (showReportModal()) {
      <div
        class="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/50 p-3 sm:items-center"
        role="dialog"
        aria-modal="true"
        aria-labelledby="citizen-report-heading"
      >
        <div class="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-xl">
          <div class="flex items-center justify-between">
            <h2 id="citizen-report-heading" class="text-base font-bold text-slate-900">
              {{ langSvc.dict().citizen.reportTitle }}
            </h2>
            <button
              type="button"
              (click)="closeReportModal()"
              class="rounded p-1 text-slate-500 hover:bg-slate-100"
              [attr.aria-label]="langSvc.dict().app.close"
            >
              ✕
            </button>
          </div>

          @if (submittedTrackingId(); as tid) {
            <div class="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-center">
              <p class="text-sm font-bold text-emerald-800">
                {{ langSvc.dict().citizen.reportSuccessTitle }}
              </p>
              <p class="mt-2 text-xs text-slate-600">
                {{ langSvc.dict().citizen.trackingIdLabel }}
              </p>
              <p class="mt-1 font-mono-tabular text-lg font-bold text-[#0F4C5C]">{{ tid }}</p>
              <button
                type="button"
                (click)="closeReportModal()"
                class="mt-4 rounded-lg bg-[#0F4C5C] px-4 py-2 text-xs font-semibold text-white"
              >
                {{ langSvc.dict().app.close }}
              </button>
            </div>
          } @else {
            <form (ngSubmit)="submitGrievance()" class="mt-4 space-y-3">
              <div>
                <label for="citizen-issue-type" class="block text-xs font-medium text-slate-700">
                  {{ langSvc.dict().citizen.issueCategory }}
                </label>
                <select
                  id="citizen-issue-type"
                  name="issueType"
                  [(ngModel)]="issueType"
                  class="mt-1 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-xs text-slate-800"
                >
                  <option [value]="langSvc.dict().citizen.issuePothole">
                    {{ langSvc.dict().citizen.issuePothole }}
                  </option>
                  <option [value]="langSvc.dict().citizen.issueLeakage">
                    {{ langSvc.dict().citizen.issueLeakage }}
                  </option>
                  <option [value]="langSvc.dict().citizen.issueDrainBlock">
                    {{ langSvc.dict().citizen.issueDrainBlock }}
                  </option>
                  <option [value]="langSvc.dict().citizen.issueLightOff">
                    {{ langSvc.dict().citizen.issueLightOff }}
                  </option>
                  <option [value]="langSvc.dict().citizen.issueStructural">
                    {{ langSvc.dict().citizen.issueStructural }}
                  </option>
                </select>
              </div>

              <div>
                <label for="citizen-issue-desc" class="sr-only">
                  {{ langSvc.dict().citizen.issueDescPlaceholder }}
                </label>
                <textarea
                  id="citizen-issue-desc"
                  name="issueDescription"
                  rows="3"
                  [(ngModel)]="issueDescription"
                  [placeholder]="langSvc.dict().citizen.issueDescPlaceholder"
                  class="w-full rounded-lg border border-slate-300 p-2.5 text-sm text-slate-800 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
                ></textarea>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <label
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 font-medium hover:bg-slate-100"
                >
                  <span>{{ langSvc.dict().citizen.attachPhoto }}</span>
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    (change)="onPhotoSelected($event)"
                    class="sr-only"
                  />
                </label>

                @if (gpsLat() !== null && gpsLng() !== null) {
                  <span class="font-mono-tabular text-[11px] text-emerald-700">
                    {{ langSvc.dict().citizen.gpsCaptured }}: {{ gpsLat()!.toFixed(4) }},
                    {{ gpsLng()!.toFixed(4) }}
                  </span>
                }
              </div>

              <button
                type="submit"
                [disabled]="submittingReport()"
                class="w-full rounded-lg bg-[#0F4C5C] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0B3945] disabled:bg-slate-400"
              >
                {{
                  submittingReport()
                    ? langSvc.dict().citizen.submittingReport
                    : langSvc.dict().citizen.submitReport
                }}
              </button>
            </form>
          }
        </div>
      </div>
    }
  `,
})
export class CitizenQrComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  private readonly apiSvc = inject(ApiService);
  private readonly mediaSvc = inject(EdgeMediaService);
  private readonly toastSvc = inject(ToastService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  readonly qrToken = signal<string>('');
  readonly loading = signal<boolean>(false);
  private readonly rawError = signal<unknown | null>(null);
  readonly errorMessage = computed<string | null>(() => {
    const err = this.rawError();
    return err ? formatProblemMessage(err, this.langSvc.lang()) : null;
  });
  readonly asset = signal<Asset | null>(null);
  readonly recentReports = signal<CitizenReport[]>([]);
  readonly serverBannerTa = signal<string | null>(null);
  readonly serverBannerEn = signal<string | null>(null);

  readonly showReportModal = signal<boolean>(false);
  readonly submittingReport = signal<boolean>(false);
  readonly submittedTrackingId = signal<string | null>(null);
  readonly attachedPhotoDataUrl = signal<string | undefined>(undefined);
  readonly gpsLat = signal<number | null>(null);
  readonly gpsLng = signal<number | null>(null);

  lookupInput = '';
  issueType = '';
  issueDescription = '';

  readonly govtBanner = computed(() => {
    if (this.langSvc.lang() === 'ta') {
      return this.serverBannerTa() || this.langSvc.dict().app.govtBanner;
    }
    return this.serverBannerEn() || this.langSvc.dict().app.govtBanner;
  });

  readonly safePhotoUrl = computed(() => sanitizeMediaUrl(this.asset()?.photoUrl));
  readonly band = computed<ConditionBand>(() =>
    resolveConditionBand(this.asset()?.currentAci ?? 0)
  );
  readonly dlpInfo = computed(() => {
    const a = this.asset();
    return a ? getActiveDlpInfo(a) : null;
  });
  readonly latestWork = computed(() => {
    const a = this.asset();
    if (!a || a.workHistory.length === 0) return null;
    return [...a.workHistory].sort((x, y) => y.year - x.year)[0];
  });
  readonly totalSpendLakhs = computed(() => {
    const a = this.asset();
    return a ? getTotalAssetSpendLakhs(a) : 0;
  });

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.showReportModal()) {
      this.closeReportModal();
    }
  }

  ngOnInit(): void {
    this.issueType = this.langSvc.dict().citizen.issuePothole;
    this.route.paramMap.subscribe((params) => {
      const token = (params.get('qrToken') ?? '').trim();
      this.qrToken.set(token);
      if (token && token !== 'lookup') {
        this.lookupInput = token;
        void this.loadPublicAsset(token);
      } else {
        this.asset.set(null);
        this.recentReports.set([]);
        this.rawError.set(null);
      }
    });
  }

  lookupToken(): void {
    const next = this.lookupInput.trim();
    if (!next) return;
    void this.router.navigate(['/asset', next]);
  }

  async loadPublicAsset(token: string): Promise<void> {
    this.loading.set(true);
    this.rawError.set(null);
    this.asset.set(null);
    this.recentReports.set([]);
    try {
      const res = await this.apiSvc.client.getPublicAsset(token);
      this.asset.set(res.asset);
      this.recentReports.set(res.recentReports ?? []);
      this.serverBannerTa.set(res.govtBannerTa ?? null);
      this.serverBannerEn.set(res.govtBannerEn ?? null);
    } catch (err) {
      this.rawError.set(err);
    } finally {
      this.loading.set(false);
    }
  }

  openReportModal(): void {
    this.issueType = this.langSvc.dict().citizen.issuePothole;
    this.issueDescription = '';
    this.attachedPhotoDataUrl.set(undefined);
    this.submittedTrackingId.set(null);
    this.showReportModal.set(true);
    this.captureGps();
  }

  closeReportModal(): void {
    this.showReportModal.set(false);
  }

  private captureGps(): void {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        this.gpsLat.set(pos.coords.latitude);
        this.gpsLng.set(pos.coords.longitude);
      },
      () => {
        this.gpsLat.set(null);
        this.gpsLng.set(null);
      },
      {enableHighAccuracy: true, timeout: 6000}
    );
  }

  async onPhotoSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    try {
      const analysis = await this.mediaSvc.processImageFile(file);
      this.attachedPhotoDataUrl.set(analysis.dataUrl);
    } catch {
      this.toastSvc.push(this.langSvc.dict().errors.genericError, 'error');
    } finally {
      input.value = '';
    }
  }

  async submitGrievance(): Promise<void> {
    const token = this.qrToken();
    const desc = this.issueDescription.trim();
    if (!token || !desc) {
      this.toastSvc.push(this.langSvc.dict().citizen.descRequired, 'warning');
      return;
    }

    this.submittingReport.set(true);
    try {
      const created = await this.apiSvc.client.submitPublicAssetReport(token, {
        issueType: this.issueType,
        description: desc,
        photoDataUrl: this.attachedPhotoDataUrl(),
        lat: this.gpsLat(),
        lng: this.gpsLng(),
      });
      this.submittedTrackingId.set(created.trackingId);
      this.recentReports.update((prev) => [created, ...prev]);
    } catch (err) {
      this.toastSvc.push(formatProblemMessage(err, this.langSvc.lang()), 'error');
    } finally {
      this.submittingReport.set(false);
    }
  }

  conditionBadgeClass(band: ConditionBand): string {
    switch (band) {
      case 'GOOD':
        return 'bg-emerald-600 text-white';
      case 'FAIR':
        return 'bg-amber-600 text-white';
      case 'POOR':
        return 'bg-orange-600 text-white';
      case 'CRITICAL':
        return 'bg-red-700 text-white';
    }
  }
}
