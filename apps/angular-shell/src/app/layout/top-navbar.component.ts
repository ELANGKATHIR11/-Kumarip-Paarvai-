import {ChangeDetectionStrategy, Component, inject} from '@angular/core';
import {Router, RouterLink, RouterLinkActive} from '@angular/router';
import {AuthService} from '../core/auth.service';
import {BootstrapService} from '../core/bootstrap.service';
import {LanguageService} from '../core/language.service';
import {PwaInstallService} from '../core/pwa-install.service';

@Component({
  selector: 'kkh-top-navbar',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, RouterLinkActive],
  template: `
    <header
      class="no-print sticky top-0 z-40 h-14 w-full border-b border-slate-200 bg-white/95 backdrop-blur-sm"
    >
      <div class="mx-auto flex h-full max-w-[1920px] items-center justify-between gap-2 px-3 sm:px-4">
        <!-- Brand & Dynamic District Identity -->
        <a
          [routerLink]="authSvc.isAuthenticated() ? '/dashboard' : '/login'"
          class="flex min-w-0 items-center gap-2.5 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          <span
            class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[#0F4C5C] text-white"
            aria-hidden="true"
          >
            <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.8">
              <path d="M12 3L4 7v5c0 5 3.4 8.7 8 10 4.6-1.3 8-5 8-10V7l-8-4z" />
              <path d="M9 12h6M12 9v6" stroke-linecap="round" />
            </svg>
          </span>
          <div class="min-w-0 leading-tight">
            <span class="block truncate text-sm font-semibold tracking-tight text-slate-900">
              {{ langSvc.dict().app.title }}
            </span>
            <p class="hidden truncate text-[11px] text-slate-500 md:block">
              @if (bootstrapSvc.config(); as cfg) {
                {{ langSvc.lang() === 'ta' ? cfg.districtNameTa : cfg.districtNameEn }} ·
                {{ langSvc.lang() === 'ta' ? cfg.govtBannerTa : cfg.govtBannerEn }}
              } @else {
                {{ langSvc.dict().app.subtitle }}
              }
            </p>
          </div>
        </a>

        <!-- Desktop Navigation (Authenticated Officials) -->
        @if (authSvc.isAuthenticated()) {
          <nav class="hidden items-center gap-1 lg:flex" aria-label="Primary Navigation">
            <a
              routerLink="/dashboard"
              routerLinkActive="bg-[#EEF6F8] text-[#0F4C5C] font-semibold border-[#0F4C5C]/25"
              [routerLinkActiveOptions]="{exact: false}"
              class="inline-flex items-center gap-1.5 rounded-md border border-transparent px-3 py-1.5 text-[13px] font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
                <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
                <line x1="9" y1="3" x2="9" y2="18" />
                <line x1="15" y1="6" x2="15" y2="21" />
              </svg>
              <span>{{ langSvc.dict().nav.map }}</span>
            </a>

            <a
              routerLink="/field"
              routerLinkActive="bg-[#EEF6F8] text-[#0F4C5C] font-semibold border-[#0F4C5C]/25"
              class="inline-flex items-center gap-1.5 rounded-md border border-transparent px-3 py-1.5 text-[13px] font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
                <rect x="5" y="2" width="14" height="20" rx="2" />
                <line x1="12" y1="18" x2="12.01" y2="18" />
              </svg>
              <span>{{ langSvc.dict().nav.field }}</span>
            </a>

            <a
              routerLink="/asset/lookup"
              routerLinkActive="bg-[#EEF6F8] text-[#0F4C5C] font-semibold border-[#0F4C5C]/25"
              class="inline-flex items-center gap-1.5 rounded-md border border-transparent px-3 py-1.5 text-[13px] font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
                <rect x="3" y="3" width="7" height="7" />
                <rect x="14" y="3" width="7" height="7" />
                <rect x="3" y="14" width="7" height="7" />
                <path d="M14 14h3v3h-3zM18 18h3v3h-3z" />
              </svg>
              <span>{{ langSvc.dict().nav.citizen }}</span>
            </a>

            @if (authSvc.role() === 'DRDA_ADMIN' || authSvc.role() === 'BLOCK_ENGINEER') {
              <a
                routerLink="/reports"
                routerLinkActive="bg-[#EEF6F8] text-[#0F4C5C] font-semibold border-[#0F4C5C]/25"
                class="inline-flex items-center gap-1.5 rounded-md border border-transparent px-3 py-1.5 text-[13px] font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
              >
                <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                  <line x1="8" y1="13" x2="16" y2="13" />
                  <line x1="8" y1="17" x2="14" y2="17" />
                </svg>
                <span>{{ langSvc.dict().nav.reports }}</span>
              </a>
            }
          </nav>
        }

        <!-- Right Controls: Sentinel Link + Verified Identity + Language Toggle + PWA Install -->
        <div class="flex shrink-0 items-center gap-2">
          @if (authSvc.isAuthenticated() && authSvc.user(); as user) {
            <!-- Security Sentinel Status Indicator -->
            <a
              routerLink="/reports"
              [queryParams]="{tab: 'AGENTS_SECURITY'}"
              class="hidden xl:inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-[11px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
              [class]="sentinelBadgeClass()"
            >
              <span
                class="h-2 w-2 rounded-full"
                [class]="
                  bootstrapSvc.sentinelStatus() === 'ALERT'
                    ? 'bg-red-600'
                    : bootstrapSvc.sentinelStatus() === 'ACTIVE'
                      ? 'bg-emerald-600'
                      : 'bg-slate-400'
                "
                aria-hidden="true"
              ></span>
              <span>{{ sentinelLabel() }}</span>
            </a>

            <!-- Server-Verified Role Badge (Zero Client-Side Spoofing) -->
            <div
              class="hidden sm:flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
            >
              <span class="font-semibold text-[#0F4C5C]">
                {{ langSvc.dict().roles[user.role] }}
              </span>
              @if (user.assignedBlockCode) {
                <span class="text-slate-300">|</span>
                <span class="font-mono-tabular text-[11px] text-slate-600">
                  {{ user.assignedBlockCode }}
                </span>
              }
            </div>

            <button
              type="button"
              (click)="handleLogout()"
              class="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
            >
              {{ langSvc.dict().app.signOut }}
            </button>
          }

          <!-- Instant Bilingual Segmented Toggle -->
          <div
            role="group"
            aria-label="Language switcher"
            class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-slate-100 p-0.5"
          >
            <button
              type="button"
              data-testid="lang-ta-btn"
              (click)="langSvc.setLang('ta')"
              [class]="
                langSvc.lang() === 'ta'
                  ? 'rounded bg-[#0F4C5C] px-2.5 py-1 text-xs font-semibold text-white shadow-xs transition-colors'
                  : 'rounded px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 transition-colors'
              "
            >
              தமிழ்
            </button>
            <button
              type="button"
              data-testid="lang-en-btn"
              (click)="langSvc.setLang('en')"
              [class]="
                langSvc.lang() === 'en'
                  ? 'rounded bg-[#0F4C5C] px-2.5 py-1 text-xs font-semibold text-white shadow-xs transition-colors'
                  : 'rounded px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 transition-colors'
              "
            >
              EN
            </button>
          </div>

          @if (pwaSvc.showInstallButton()) {
            <button
              type="button"
              (click)="pwaSvc.triggerInstall()"
              class="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#0F4C5C]/30 bg-[#EEF6F8] px-2.5 text-xs font-semibold text-[#0F4C5C] transition-colors hover:bg-[#0F4C5C] hover:text-white"
            >
              <svg viewBox="0 0 24 24" class="h-3.5 w-3.5" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="7 10 12 15 17 10" />
                <line x1="12" y1="15" x2="12" y2="3" />
              </svg>
              <span class="hidden md:inline">{{ langSvc.dict().app.installApp }}</span>
            </button>
          }
        </div>
      </div>
    </header>

    <!-- Mobile / Tablet Bottom Navigation Bar (Authenticated Officials) -->
    @if (authSvc.isAuthenticated()) {
      <nav
        class="no-print fixed inset-x-0 bottom-0 z-40 grid h-14 grid-cols-4 border-t border-slate-200 bg-white/95 backdrop-blur-sm lg:hidden"
        aria-label="Mobile Navigation"
      >
        <a
          routerLink="/dashboard"
          routerLinkActive="text-[#0F4C5C] font-semibold bg-[#EEF6F8]/70"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-600"
        >
          <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
            <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
          </svg>
          <span class="max-w-[84px] truncate">{{ langSvc.dict().nav.map }}</span>
        </a>
        <a
          routerLink="/field"
          routerLinkActive="text-[#0F4C5C] font-semibold bg-[#EEF6F8]/70"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-600"
        >
          <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
            <rect x="5" y="2" width="14" height="20" rx="2" />
            <line x1="12" y1="18" x2="12.01" y2="18" />
          </svg>
          <span class="max-w-[84px] truncate">{{ langSvc.dict().nav.field }}</span>
        </a>
        <a
          routerLink="/asset/lookup"
          routerLinkActive="text-[#0F4C5C] font-semibold bg-[#EEF6F8]/70"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-600"
        >
          <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
            <rect x="3" y="3" width="7" height="7" />
            <rect x="14" y="3" width="7" height="7" />
            <rect x="3" y="14" width="7" height="7" />
          </svg>
          <span class="max-w-[84px] truncate">{{ langSvc.dict().nav.citizen }}</span>
        </a>
        <a
          routerLink="/reports"
          routerLinkActive="text-[#0F4C5C] font-semibold bg-[#EEF6F8]/70"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-600"
        >
          <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.9">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
          </svg>
          <span class="max-w-[84px] truncate">{{ langSvc.dict().nav.reports }}</span>
        </a>
      </nav>
    }

    @if (pwaSvc.showIosModal()) {
      <div
        class="no-print fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
        role="dialog"
        aria-modal="true"
      >
        <div class="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-5 shadow-xl">
          <h2 class="text-base font-semibold text-slate-900">
            {{ langSvc.dict().app.installIosTitle }}
          </h2>
          <p class="mt-2 text-sm text-slate-600">
            {{ langSvc.dict().app.installIosBody }}
          </p>
          <div class="mt-4 flex justify-end">
            <button
              type="button"
              (click)="pwaSvc.closeIosModal()"
              class="rounded-md bg-[#0F4C5C] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0B3945]"
            >
              {{ langSvc.dict().app.close }}
            </button>
          </div>
        </div>
      </div>
    }
  `,
})
export class TopNavbarComponent {
  readonly langSvc = inject(LanguageService);
  readonly authSvc = inject(AuthService);
  readonly bootstrapSvc = inject(BootstrapService);
  readonly pwaSvc = inject(PwaInstallService);
  private readonly router = inject(Router);

  sentinelLabel(): string {
    const status = this.bootstrapSvc.sentinelStatus();
    if (status === 'ALERT') return this.langSvc.dict().app.sentinelAlert;
    if (status === 'ACTIVE') return this.langSvc.dict().app.sentinelOnline;
    return this.langSvc.dict().app.sentinelOffline;
  }

  sentinelBadgeClass(): string {
    const status = this.bootstrapSvc.sentinelStatus();
    if (status === 'ALERT') {
      return 'border-red-200 bg-red-50 text-red-800 hover:bg-red-100';
    }
    if (status === 'ACTIVE') {
      return 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100';
    }
    return 'border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100';
  }

  async handleLogout(): Promise<void> {
    await this.authSvc.logout();
    await this.router.navigateByUrl('/login');
  }
}
