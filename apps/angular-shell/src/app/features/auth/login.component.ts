import {ChangeDetectionStrategy, Component, OnInit, computed, inject, signal} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {ActivatedRoute, Router} from '@angular/router';
import {formatProblemMessage, type TenantSummary} from '@kkh25/shared-core';
import {environment} from '../../../environments/environment';
import {AuthService} from '../../core/auth.service';
import {LanguageService} from '../../core/language.service';
import {ToastService} from '../../core/toast.service';

@Component({
  selector: 'kkh-login',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <div class="mx-auto flex min-h-[calc(100vh-3.5rem)] max-w-5xl items-center justify-center px-4 py-10">
      <div class="grid w-full grid-cols-1 gap-6 lg:grid-cols-12">
        <!-- Official Sign In Card -->
        <section
          class="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8 lg:col-span-7"
          aria-labelledby="login-heading"
        >
          <div class="mb-6 flex items-start gap-3">
            <span
              class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#0F4C5C] text-white"
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.9">
                <path d="M12 3L4 7v5c0 5 3.4 8.7 8 10 4.6-1.3 8-5 8-10V7l-8-4z" />
                <path d="M9 12l2 2 4-4" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </span>
            <div>
              <p class="text-[11px] font-semibold uppercase tracking-wide text-[#0F4C5C]">
                {{ langSvc.dict().app.govtBanner }}
              </p>
              <h1 id="login-heading" class="mt-1 text-xl font-bold text-slate-900">
                {{ langSvc.dict().auth.title }}
              </h1>
              <p class="mt-1 text-xs text-slate-500">
                {{ langSvc.dict().auth.subtitle }}
              </p>
            </div>
          </div>

          @if (tenantsError()) {
            <div
              role="alert"
              class="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
            >
              <p class="font-semibold">{{ langSvc.dict().auth.tenantUnavailable }}</p>
              <p class="mt-1 opacity-85">{{ tenantsError() }}</p>
              <button
                type="button"
                (click)="loadTenants()"
                class="mt-2 rounded bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-900 border border-amber-300 hover:bg-amber-100"
              >
                {{ langSvc.dict().app.retry }}
              </button>
            </div>
          }

          @if (formError()) {
            <div
              role="alert"
              class="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
            >
              {{ formError() }}
            </div>
          }

          <form (ngSubmit)="submitLogin()" class="space-y-4" novalidate>
            <div>
              <label for="login-tenant" class="block text-xs font-semibold text-slate-700">
                {{ langSvc.dict().auth.tenantLabel }}
              </label>
              @if (loadingTenants()) {
                <div class="mt-1.5 h-10 w-full animate-pulse rounded-lg bg-slate-100"></div>
              } @else {
                <select
                  id="login-tenant"
                  name="tenantId"
                  [(ngModel)]="tenantId"
                  class="mt-1.5 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
                >
                  @for (tenant of tenants(); track tenant.id) {
                    <option [value]="tenant.id">
                      {{ langSvc.lang() === 'ta' ? tenant.nameTa : tenant.nameEn }}
                    </option>
                  } @empty {
                    <option [value]="defaultTenantId">{{ defaultTenantId }}</option>
                  }
                </select>
              }
            </div>

            <div>
              <label for="login-email" class="block text-xs font-semibold text-slate-700">
                {{ langSvc.dict().auth.emailLabel }}
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                autocomplete="username"
                required
                [(ngModel)]="email"
                [placeholder]="langSvc.dict().auth.emailPlaceholder"
                class="mt-1.5 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
              />
            </div>

            <div>
              <label for="login-password" class="block text-xs font-semibold text-slate-700">
                {{ langSvc.dict().auth.passwordLabel }}
              </label>
              <input
                id="login-password"
                name="password"
                type="password"
                autocomplete="current-password"
                required
                [(ngModel)]="password"
                [placeholder]="langSvc.dict().auth.passwordPlaceholder"
                class="mt-1.5 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
              />
            </div>

            <button
              type="submit"
              data-testid="login-submit-btn"
              [disabled]="submitting()"
              class="h-11 w-full rounded-lg bg-[#0F4C5C] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#0B3945] disabled:bg-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#0F4C5C]"
            >
              {{ submitting() ? langSvc.dict().auth.submittingBtn : langSvc.dict().auth.submitBtn }}
            </button>
          </form>
        </section>

        <!-- Login-Free Public Citizen QR Access Card -->
        <aside
          class="flex flex-col justify-between rounded-2xl border border-slate-200 bg-[#EEF6F8]/60 p-6 lg:col-span-5"
          aria-labelledby="citizen-access-heading"
        >
          <div class="space-y-3">
            <span
              class="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-white text-[#0F4C5C] shadow-xs"
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.9">
                <rect x="3" y="3" width="7" height="7" />
                <rect x="14" y="3" width="7" height="7" />
                <rect x="3" y="14" width="7" height="7" />
                <path d="M14 14h3v3h-3zM18 18h3v3h-3z" />
              </svg>
            </span>

            <h2 id="citizen-access-heading" class="text-base font-bold text-slate-900">
              {{ langSvc.dict().auth.citizenLinkTitle }}
            </h2>
            <p class="text-xs leading-relaxed text-slate-600">
              {{ langSvc.dict().auth.citizenLinkHint }}
            </p>

            <form (ngSubmit)="openCitizenCard()" class="space-y-2.5 pt-2">
              <label for="citizen-qr-token" class="sr-only">
                {{ langSvc.dict().citizen.lookupLabel }}
              </label>
              <input
                id="citizen-qr-token"
                name="citizenQrToken"
                type="text"
                [(ngModel)]="citizenQrToken"
                [placeholder]="langSvc.dict().auth.citizenTokenPlaceholder"
                class="h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
              />
              <button
                type="submit"
                data-testid="open-citizen-card-btn"
                class="h-10 w-full rounded-lg border border-[#0F4C5C] bg-white px-4 text-xs font-semibold text-[#0F4C5C] transition-colors hover:bg-[#0F4C5C] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
              >
                {{ langSvc.dict().auth.citizenOpenBtn }}
              </button>
            </form>
          </div>

          <div class="mt-6 border-t border-slate-200/80 pt-3 text-[11px] text-slate-500">
            <span class="font-medium text-slate-700">{{ langSvc.dict().app.shortTitle }}</span>
            <span class="mx-1.5">·</span>
            <span>{{ langSvc.dict().app.subtitle }}</span>
          </div>
        </aside>
      </div>
    </div>
  `,
})
export class LoginComponent implements OnInit {
  readonly langSvc = inject(LanguageService);
  private readonly authSvc = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly toastSvc = inject(ToastService);

  readonly defaultTenantId = environment.defaultTenantId;
  readonly tenants = signal<TenantSummary[]>([]);
  readonly loadingTenants = signal<boolean>(true);
  private readonly rawTenantsError = signal<unknown | null>(null);
  readonly tenantsError = computed<string | null>(() => {
    const err = this.rawTenantsError();
    return err ? formatProblemMessage(err, this.langSvc.lang()) : null;
  });
  readonly submitting = signal<boolean>(false);
  readonly formError = signal<string | null>(null);

  tenantId = environment.defaultTenantId;
  email = '';
  password = '';
  citizenQrToken = '';

  ngOnInit(): void {
    if (this.authSvc.isAuthenticated()) {
      void this.router.navigateByUrl('/dashboard');
      return;
    }
    void this.loadTenants();
  }

  async loadTenants(): Promise<void> {
    this.loadingTenants.set(true);
    this.rawTenantsError.set(null);
    try {
      const list = await this.authSvc.listPublicTenants();
      this.tenants.set(list);
      if (list.length > 0 && !list.some((t) => t.id === this.tenantId)) {
        this.tenantId = list[0].id;
      }
    } catch (err) {
      this.rawTenantsError.set(err);
    } finally {
      this.loadingTenants.set(false);
    }
  }

  async submitLogin(): Promise<void> {
    const trimmedEmail = this.email.trim();
    if (!this.tenantId || !trimmedEmail || !this.password) {
      this.formError.set(this.langSvc.dict().auth.requiredFields);
      return;
    }

    this.submitting.set(true);
    this.formError.set(null);
    try {
      await this.authSvc.login({
        tenantId: this.tenantId,
        email: trimmedEmail,
        password: this.password,
      });
      this.password = '';
      const returnUrl = this.route.snapshot.queryParamMap.get('returnUrl');
      const safeTarget =
        returnUrl && returnUrl.startsWith('/') && !returnUrl.startsWith('//')
          ? returnUrl
          : '/dashboard';
      await this.router.navigateByUrl(safeTarget);
    } catch (err) {
      const msg = formatProblemMessage(err, this.langSvc.lang());
      this.formError.set(msg);
      this.toastSvc.push(msg, 'error');
    } finally {
      this.submitting.set(false);
    }
  }

  openCitizenCard(): void {
    const token = this.citizenQrToken.trim() || 'lookup';
    void this.router.navigate(['/asset', token]);
  }
}
