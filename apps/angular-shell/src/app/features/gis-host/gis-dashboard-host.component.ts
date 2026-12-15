import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  NgZone,
  afterNextRender,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import {ActivatedRoute, Router} from '@angular/router';
import type {Asset, GisDashboardProps, MountedGisApp} from '@kkh25/shared-core';
import {ApiService} from '../../core/api.service';
import {AuthService} from '../../core/auth.service';
import {BootstrapService} from '../../core/bootstrap.service';
import {LanguageService} from '../../core/language.service';
import {OfflineDbService} from '../../core/offline-db.service';
import {ToastService} from '../../core/toast.service';

@Component({
  selector: 'kkh-gis-dashboard-host',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section
      class="relative h-[calc(100vh-3.5rem-3.5rem)] w-full overflow-hidden bg-slate-100 lg:h-[calc(100vh-3.5rem)]"
      aria-label="GIS Digital Twin Dashboard"
    >
      <div #gisMountRoot class="h-full w-full"></div>

      @if (loading()) {
        <div
          class="pointer-events-none absolute inset-0 flex items-center justify-center bg-[#F8FAFC]/85"
        >
          <div class="rounded-lg border border-slate-200 bg-white px-5 py-3 shadow-sm">
            <p class="text-sm font-semibold text-[#0F4C5C]">
              {{ langSvc.dict().app.shortTitle }}
            </p>
            <p class="mt-0.5 text-xs text-slate-500">
              {{ langSvc.dict().app.loading }}
            </p>
          </div>
        </div>
      }

      @if (mountError()) {
        <div class="absolute inset-0 flex items-center justify-center bg-[#F8FAFC] p-6">
          <div class="max-w-md rounded-lg border border-red-200 bg-white p-5 shadow-sm">
            <p class="text-sm font-semibold text-red-700">{{ mountError() }}</p>
          </div>
        </div>
      }
    </section>
  `,
})
export class GisDashboardHostComponent {
  readonly langSvc = inject(LanguageService);
  private readonly authSvc = inject(AuthService);
  private readonly apiSvc = inject(ApiService);
  private readonly bootstrapSvc = inject(BootstrapService);
  private readonly offlineDb = inject(OfflineDbService);
  private readonly toastSvc = inject(ToastService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly ngZone = inject(NgZone);
  private readonly destroyRef = inject(DestroyRef);

  readonly gisMountRoot = viewChild<ElementRef<HTMLDivElement>>('gisMountRoot');
  readonly initialAssetUid = signal<string | null>(null);
  readonly cachedAssets = signal<Asset[]>([]);
  readonly loading = signal<boolean>(true);
  readonly mountError = signal<string | null>(null);

  private mounted: MountedGisApp | null = null;
  private isDestroyed = false;

  constructor() {
    const querySub = this.route.queryParamMap.subscribe((params) => {
      this.initialAssetUid.set(params.get('asset'));
    });

    effect(() => {
      const nextProps = this.buildProps();
      if (this.mounted && nextProps) {
        this.mounted.updateProps(nextProps);
      }
    });

    afterNextRender(() => {
      void this.initAndMount();
    });

    this.destroyRef.onDestroy(() => {
      this.isDestroyed = true;
      querySub.unsubscribe();
      if (this.mounted) {
        this.mounted.unmount();
        this.mounted = null;
      }
    });
  }

  private buildProps(): GisDashboardProps | null {
    const user = this.authSvc.user();
    if (!user) return null;

    return {
      lang: this.langSvc.lang(),
      user,
      bootstrap: this.bootstrapSvc.config(),
      apiBaseUrl: this.apiSvc.apiBaseUrl,
      getAccessToken: () => this.authSvc.getAccessToken(),
      onRefreshToken: () => this.authSvc.refreshAccessToken(),
      initialAssetUid: this.initialAssetUid(),
      isOnline: this.bootstrapSvc.isOnline(),
      cachedAssets: this.cachedAssets(),
      onAssetsLoaded: (assets: Asset[]) => {
        void this.offlineDb.replaceCachedAssets(assets);
      },
      onNavigateToField: (assetUid: string) => {
        this.ngZone.run(() => {
          void this.router.navigate(
            ['/field'],
            assetUid ? {queryParams: {asset: assetUid}} : undefined
          );
        });
      },
      onNavigateToCitizenCard: (qrToken: string) => {
        this.ngZone.run(() => {
          void this.router.navigate(['/asset', qrToken]);
        });
      },
      onNavigateToReports: () => {
        this.ngZone.run(() => {
          void this.router.navigate(['/reports'], {queryParams: {tab: 'INTEROP'}});
        });
      },
      onToast: (message, tone) => {
        this.ngZone.run(() => {
          this.toastSvc.push(message, tone);
        });
      },
    };
  }

  private async initAndMount(): Promise<void> {
    const hostEl = this.gisMountRoot()?.nativeElement;
    if (!hostEl) return;

    try {
      const cached = await this.offlineDb.listCachedAssets();
      if (this.isDestroyed) return;
      this.cachedAssets.set(cached);

      const props = this.buildProps();
      if (!props) {
        this.loading.set(false);
        return;
      }

      const mod = await import('@kkh25/react-gis-studio');
      if (this.isDestroyed) return;

      this.mounted = mod.mountGisDashboard(hostEl, props);
      this.loading.set(false);
    } catch (err) {
      if (this.isDestroyed) return;
      this.loading.set(false);
      this.mountError.set(
        err instanceof Error ? err.message : 'Unable to initialize GIS Dashboard engine.'
      );
    }
  }
}
