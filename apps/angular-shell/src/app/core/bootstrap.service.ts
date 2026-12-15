import {Injectable, effect, inject, signal} from '@angular/core';
import {formatProblemMessage, type TenantBootstrapConfig} from '@kkh25/shared-core';
import {ApiService} from './api.service';
import {AuthService} from './auth.service';
import {LanguageService} from './language.service';
import {OfflineDbService} from './offline-db.service';

export type SentinelStatus = 'ACTIVE' | 'ALERT' | 'OFFLINE';

@Injectable({providedIn: 'root'})
export class BootstrapService {
  private readonly apiSvc = inject(ApiService);
  private readonly authSvc = inject(AuthService);
  private readonly offlineDb = inject(OfflineDbService);
  private readonly langSvc = inject(LanguageService);

  readonly config = signal<TenantBootstrapConfig | null>(null);
  readonly loading = signal<boolean>(false);
  readonly error = signal<string | null>(null);
  readonly isOnline = signal<boolean>(typeof navigator !== 'undefined' ? navigator.onLine : true);
  readonly sentinelStatus = signal<SentinelStatus>('OFFLINE');
  readonly activeThreatCount = signal<number>(0);

  constructor() {
    if (typeof window !== 'undefined') {
      window.addEventListener('online', () => {
        this.isOnline.set(true);
        if (this.authSvc.isAuthenticated()) {
          void this.loadBootstrap();
        }
      });
      window.addEventListener('offline', () => {
        this.isOnline.set(false);
        this.sentinelStatus.set('OFFLINE');
      });
    }

    effect(() => {
      const authed = this.authSvc.isAuthenticated();
      const tenantId = this.authSvc.tenantId();
      if (authed && tenantId) {
        void this.loadBootstrap();
      } else {
        this.config.set(null);
        this.sentinelStatus.set('OFFLINE');
        this.activeThreatCount.set(0);
      }
    });
  }

  async loadBootstrap(): Promise<void> {
    const tenantId = this.authSvc.tenantId() ?? undefined;
    this.loading.set(true);
    this.error.set(null);

    if (!this.isOnline()) {
      const cached = await this.offlineDb.getBootstrap(tenantId);
      this.config.set(cached);
      this.loading.set(false);
      this.sentinelStatus.set('OFFLINE');
      return;
    }

    try {
      const liveConfig = await this.apiSvc.client.getBootstrap();
      this.config.set(liveConfig);
      await this.offlineDb.saveBootstrap(liveConfig);
      void this.refreshSentinelStatus();
    } catch (err) {
      const cached = await this.offlineDb.getBootstrap(tenantId);
      if (cached) {
        this.config.set(cached);
      }
      this.error.set(formatProblemMessage(err, this.langSvc.lang()));
      this.sentinelStatus.set('OFFLINE');
    } finally {
      this.loading.set(false);
    }
  }

  async refreshSentinelStatus(): Promise<void> {
    if (!this.isOnline() || !this.authSvc.isAuthenticated()) {
      this.sentinelStatus.set('OFFLINE');
      return;
    }
    try {
      const threats = await this.apiSvc.client.listSecurityThreats();
      const highAlerts = threats.filter((t) => t.severity === 'HIGH' && !t.blocked).length;
      this.activeThreatCount.set(threats.length);
      this.sentinelStatus.set(highAlerts > 0 ? 'ALERT' : 'ACTIVE');
    } catch {
      this.sentinelStatus.set('OFFLINE');
    }
  }
}
