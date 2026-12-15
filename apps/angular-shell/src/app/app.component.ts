import {ChangeDetectionStrategy, Component, inject} from '@angular/core';
import {RouterOutlet} from '@angular/router';
import {LanguageService} from './core/language.service';
import {ToastService, type ToastTone} from './core/toast.service';
import {TopNavbarComponent} from './layout/top-navbar.component';

@Component({
  selector: 'kkh-root',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, TopNavbarComponent],
  template: `
    <div class="flex min-h-screen flex-col bg-[#F8FAFC] text-[#0F172A]">
      <kkh-top-navbar />

      <main class="flex-1">
        <router-outlet />
      </main>

      <!-- Global Non-Blocking ARIA Live Toast Host -->
      <div
        class="no-print pointer-events-none fixed bottom-16 right-4 z-50 flex max-w-sm flex-col gap-2 lg:bottom-5"
        aria-live="polite"
        aria-atomic="true"
      >
        @for (toast of toastSvc.toasts(); track toast.id) {
          <div
            [class]="toastClass(toast.tone)"
            class="pointer-events-auto flex items-center justify-between gap-3 rounded-lg border px-3.5 py-2.5 text-xs font-medium shadow-lg"
          >
            <span>{{ toast.message }}</span>
            <button
              type="button"
              (click)="toastSvc.dismiss(toast.id)"
              class="shrink-0 opacity-70 hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] rounded"
              [attr.aria-label]="langSvc.dict().app.close"
            >
              ✕
            </button>
          </div>
        }
      </div>
    </div>
  `,
})
export class AppComponent {
  readonly langSvc = inject(LanguageService);
  readonly toastSvc = inject(ToastService);

  toastClass(tone: ToastTone): string {
    switch (tone) {
      case 'success':
        return 'border-emerald-200 bg-emerald-50 text-emerald-900';
      case 'warning':
        return 'border-amber-200 bg-amber-50 text-amber-900';
      case 'error':
        return 'border-red-200 bg-red-50 text-red-900';
      default:
        return 'border-slate-200 bg-white text-slate-800';
    }
  }
}
