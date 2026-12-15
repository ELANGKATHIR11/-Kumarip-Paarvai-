import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import {
  getActiveDlpInfo,
  haversineMeters,
  type Asset,
} from '@kkh25/shared-core';
import {LanguageService} from '../../../core/language.service';
import {ToastService} from '../../../core/toast.service';

interface RankedAsset {
  asset: Asset;
  distanceMeters: number | null;
  dlpActive: boolean;
}

@Component({
  selector: 'kkh-qr-asset-picker',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-bold text-slate-900">
          {{ langSvc.dict().field.step1Title }}
        </h2>
        <div class="flex items-center gap-2">
          <button
            type="button"
            (click)="toggleScanner()"
            class="rounded-lg border border-[#0F4C5C] px-3 py-1.5 text-xs font-semibold text-[#0F4C5C] hover:bg-[#EEF6F8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
          >
            {{
              scannerActive()
                ? langSvc.dict().field.stopScanBtn
                : langSvc.dict().field.scanQrBtn
            }}
          </button>
        </div>
      </div>

      @if (scannerActive()) {
        <div class="mb-3 overflow-hidden rounded-lg border border-slate-300 bg-slate-950 p-2">
          <div id="kkh-qr-reader" class="mx-auto max-w-xs"></div>
        </div>
      }

      @if (cameraNotice()) {
        <p class="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {{ cameraNotice() }}
        </p>
      }

      @if (selectedAsset(); as sel) {
        <div
          class="mb-3 flex items-center justify-between gap-2 rounded-lg border border-[#0F4C5C]/30 bg-[#EEF6F8] px-3 py-2.5 text-xs"
        >
          <div class="min-w-0">
            <span class="font-semibold text-[#0F4C5C]">
              {{ langSvc.dict().field.selectedAssetLabel }}:
            </span>
            <span class="ml-1 font-bold text-slate-900">
              {{ langSvc.lang() === 'ta' ? sel.nameTa : sel.nameEn }}
            </span>
            <span class="ml-1.5 font-mono-tabular text-[11px] text-slate-600">{{ sel.uid }}</span>
          </div>
          <button
            type="button"
            (click)="assetSelected.emit(null)"
            class="shrink-0 text-slate-500 hover:text-slate-800"
            [attr.aria-label]="langSvc.dict().app.close"
          >
            ✕
          </button>
        </div>
      }

      <div class="mb-2 flex items-center justify-between text-xs text-slate-500">
        <span class="font-medium text-slate-700">
          {{ langSvc.dict().field.nearbyAssets }} ({{ rankedAssets().length }})
        </span>
        @if (userCoords() === null) {
          <span class="text-[11px]">{{ langSvc.dict().field.gpsUnavailable }}</span>
        }
      </div>

      @if (rankedAssets().length === 0) {
        <div class="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-5 text-center text-xs text-slate-600">
          {{ langSvc.dict().field.noCachedAssets }}
        </div>
      } @else {
        <div class="grid max-h-60 grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
          @for (item of rankedAssets(); track item.asset.uid) {
            <button
              type="button"
              (click)="assetSelected.emit(item.asset)"
              [class]="
                selectedAsset()?.uid === item.asset.uid
                  ? 'border-[#0F4C5C] bg-[#EEF6F8]'
                  : 'border-slate-200 bg-white hover:bg-slate-50'
              "
              class="rounded-lg border p-2.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              <div class="flex items-start justify-between gap-2">
                <span class="line-clamp-2 text-xs font-semibold text-slate-900">
                  {{ langSvc.lang() === 'ta' ? item.asset.nameTa : item.asset.nameEn }}
                </span>
                @if (item.distanceMeters !== null) {
                  <span class="shrink-0 font-mono-tabular text-[11px] font-medium text-[#0F4C5C]">
                    {{ item.distanceMeters }} {{ langSvc.dict().field.distanceMeters }}
                  </span>
                }
              </div>
              <div class="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                <span class="font-mono-tabular truncate">{{ item.asset.uid }}</span>
                @if (item.dlpActive) {
                  <span class="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
                    {{ langSvc.dict().field.dlpProtectedShort }}
                  </span>
                }
              </div>
            </button>
          }
        </div>
      }
    </section>
  `,
})
export class QrAssetPickerComponent implements OnDestroy {
  readonly langSvc = inject(LanguageService);
  private readonly toastSvc = inject(ToastService);

  readonly assets = input.required<Asset[]>();
  readonly selectedAsset = input<Asset | null>(null);
  readonly userCoords = input<{lat: number; lng: number} | null>(null);
  readonly assetSelected = output<Asset | null>();

  readonly scannerActive = signal<boolean>(false);
  readonly cameraNotice = signal<string | null>(null);

  private qrScanner: {stop: () => Promise<void>; clear: () => void} | null = null;

  readonly rankedAssets = computed<RankedAsset[]>(() => {
    const coords = this.userCoords();
    const list = this.assets().map((asset) => {
      const distanceMeters = coords
        ? haversineMeters(coords.lat, coords.lng, asset.centroid[1], asset.centroid[0])
        : null;
      return {
        asset,
        distanceMeters,
        dlpActive: getActiveDlpInfo(asset).isActive,
      };
    });

    if (coords) {
      return list.sort((a, b) => (a.distanceMeters ?? 0) - (b.distanceMeters ?? 0));
    }
    return list.sort((a, b) => a.asset.nameEn.localeCompare(b.asset.nameEn));
  });

  async toggleScanner(): Promise<void> {
    if (this.scannerActive()) {
      await this.stopScanner();
      return;
    }

    this.cameraNotice.set(null);
    this.scannerActive.set(true);

    // Wait a tick for #kkh-qr-reader to render in DOM, then lazy-load html5-qrcode
    await new Promise((r) => window.setTimeout(r, 40));

    try {
      const {Html5Qrcode} = await import('html5-qrcode');
      const scanner = new Html5Qrcode('kkh-qr-reader');
      this.qrScanner = scanner;

      await scanner.start(
        {facingMode: 'environment'},
        {fps: 8, qrbox: {width: 220, height: 220}},
        (decodedText: string) => {
          this.handleDecodedQr(decodedText);
        },
        () => {
          // Ignore per-frame decode misses
        }
      );
    } catch {
      this.cameraNotice.set(this.langSvc.dict().field.cameraUnavailable);
      await this.stopScanner();
    }
  }

  private handleDecodedQr(decodedText: string): void {
    const clean = decodedText.trim();
    const matched = this.assets().find(
      (a) =>
        a.qrToken === clean ||
        a.uid === clean ||
        clean.endsWith(`/asset/${a.qrToken}`)
    );
    if (matched) {
      this.assetSelected.emit(matched);
      void this.stopScanner();
    } else {
      this.toastSvc.push(this.langSvc.dict().citizen.notFoundTitle, 'warning');
    }
  }

  async stopScanner(): Promise<void> {
    if (this.qrScanner) {
      try {
        await this.qrScanner.stop();
        this.qrScanner.clear();
      } catch {
        // Ignore cleanup errors
      }
      this.qrScanner = null;
    }
    this.scannerActive.set(false);
  }

  ngOnDestroy(): void {
    void this.stopScanner();
  }
}
