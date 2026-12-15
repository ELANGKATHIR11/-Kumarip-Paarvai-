import {ChangeDetectionStrategy, Component, inject, input, signal} from '@angular/core';
import type {Inspection} from '@kkh25/shared-core';
import {LanguageService} from '../../../core/language.service';

@Component({
  selector: 'kkh-offline-sync-queue-drawer',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
      <button
        type="button"
        (click)="expanded.set(!expanded())"
        [attr.aria-expanded]="expanded()"
        class="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-bold text-slate-900 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#0F4C5C]"
      >
        <span>
          {{ langSvc.dict().field.queueDrawerTitle }} ({{ inspections().length }})
        </span>
        <span class="text-xs font-medium text-[#0F4C5C]">
          {{ expanded() ? '▲' : '▼' }}
        </span>
      </button>

      @if (expanded()) {
        <div class="border-t border-slate-200 p-4">
          @if (inspections().length === 0) {
            <p class="text-xs text-slate-500">{{ langSvc.dict().field.queueEmpty }}</p>
          } @else {
            <ul class="space-y-2.5">
              @for (item of inspections(); track item.id) {
                <li class="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <span class="font-mono-tabular font-semibold text-slate-900">
                      {{ item.assetUid }} · ACI {{ item.observedAci }}
                    </span>
                    <span
                      [class]="statusBadgeClass(item.status)"
                      class="rounded px-2 py-0.5 text-[11px] font-semibold"
                    >
                      {{ statusLabel(item.status) }}
                    </span>
                  </div>
                  <p class="mt-1 text-slate-700">{{ item.voiceNoteTa }}</p>
                  <div class="mt-1.5 flex flex-wrap items-center gap-2 font-mono-tabular text-[10px] text-slate-500">
                    <span>{{ item.timestamp }}</span>
                    @if (item.compressedSizeKb) {
                      <span>· {{ item.compressedSizeKb }} KB WebP</span>
                    }
                  </div>
                  @if (item.errorDetail) {
                    <p class="mt-1.5 rounded bg-red-50 px-2 py-1 text-[11px] text-red-700 border border-red-200">
                      {{ item.errorDetail }}
                    </p>
                  }
                </li>
              }
            </ul>
          }
        </div>
      }
    </section>
  `,
})
export class OfflineSyncQueueDrawerComponent {
  readonly langSvc = inject(LanguageService);
  readonly inspections = input.required<Inspection[]>();
  readonly expanded = signal<boolean>(true);

  statusLabel(status: Inspection['status']): string {
    const f = this.langSvc.dict().field;
    switch (status) {
      case 'QUEUED':
        return f.statusQUEUED;
      case 'UPLOADING':
        return f.statusUPLOADING;
      case 'SYNCED':
        return f.statusSYNCED;
      case 'FAILED':
        return f.statusFAILED;
    }
  }

  statusBadgeClass(status: Inspection['status']): string {
    switch (status) {
      case 'SYNCED':
        return 'bg-emerald-100 text-emerald-800';
      case 'UPLOADING':
        return 'bg-sky-100 text-sky-800';
      case 'FAILED':
        return 'bg-red-100 text-red-800';
      default:
        return 'bg-amber-100 text-amber-800';
    }
  }
}
