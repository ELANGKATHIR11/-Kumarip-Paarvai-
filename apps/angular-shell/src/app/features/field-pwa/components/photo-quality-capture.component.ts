import {
  ChangeDetectionStrategy,
  Component,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {EdgeMediaService, type EdgePhotoAnalysis} from '../../../core/edge-media.service';
import {LanguageService} from '../../../core/language.service';
import {ToastService} from '../../../core/toast.service';

@Component({
  selector: 'kkh-photo-quality-capture',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-bold text-slate-900">
          {{ langSvc.dict().field.step3Title }}
        </h2>
        <label
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#0F4C5C] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0B3945]"
        >
          <span>{{ langSvc.dict().field.capturePhotoBtn }}</span>
          <input
            type="file"
            accept="image/*"
            capture="environment"
            (change)="onFileSelected($event)"
            class="sr-only"
          />
        </label>
      </div>

      @if (processing()) {
        <div class="h-32 w-full animate-pulse rounded-lg bg-slate-100"></div>
      } @else if (photo(); as p) {
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div class="overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
            <img [src]="p.dataUrl" alt="Captured inspection frame" class="h-44 w-full object-cover" />
          </div>

          <div class="flex flex-col justify-between space-y-2 text-xs">
            <div
              class="rounded-lg border p-3"
              [class]="
                p.passed
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-amber-300 bg-amber-50 text-amber-900'
              "
            >
              @if (p.passed) {
                <p class="font-bold">{{ langSvc.dict().field.qualityPass }}</p>
              } @else if (p.isBlurry) {
                <p class="font-bold">{{ langSvc.dict().field.qualityWarnBlur }}</p>
              } @else {
                <p class="font-bold">{{ langSvc.dict().field.qualityWarnDark }}</p>
              }
              <p class="mt-1 font-mono-tabular text-[11px] opacity-85">
                Laplacian: {{ p.blurScore }} · Luminance: {{ p.brightnessScore }}
              </p>
            </div>

            <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <p class="text-[11px] font-medium text-slate-500">
                {{ langSvc.dict().field.compressionReport }}
              </p>
              <p class="mt-1 font-mono-tabular font-semibold text-slate-900">
                {{ p.originalSizeKb }} KB → {{ p.compressedSizeKb }} KB ({{ p.width }}×{{ p.height }})
              </p>
            </div>
          </div>
        </div>
      }

      <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
        <div class="flex items-center justify-between text-xs">
          <label for="field-aci-slider" class="font-semibold text-slate-700">
            {{ langSvc.dict().field.preliminaryAci }}
          </label>
          <span class="font-mono-tabular text-sm font-bold text-[#0F4C5C]">
            {{ observedAci() }} / 100
          </span>
        </div>
        <input
          id="field-aci-slider"
          type="range"
          min="0"
          max="100"
          [ngModel]="observedAci()"
          (ngModelChange)="observedAciChanged.emit($event)"
          class="mt-2 w-full accent-[#0F4C5C]"
        />
      </div>
    </section>
  `,
})
export class PhotoQualityCaptureComponent {
  readonly langSvc = inject(LanguageService);
  private readonly mediaSvc = inject(EdgeMediaService);
  private readonly toastSvc = inject(ToastService);

  readonly photo = input<EdgePhotoAnalysis | null>(null);
  readonly observedAci = input<number>(60);
  readonly photoChanged = output<EdgePhotoAnalysis | null>();
  readonly observedAciChanged = output<number>();

  readonly processing = signal<boolean>(false);

  async onFileSelected(event: Event): Promise<void> {
    const inputEl = event.target as HTMLInputElement;
    const file = inputEl.files?.[0];
    if (!file) return;

    this.processing.set(true);
    try {
      const analysis = await this.mediaSvc.processImageFile(file);
      this.photoChanged.emit(analysis);
    } catch {
      this.toastSvc.push(this.langSvc.dict().errors.genericError, 'error');
    } finally {
      this.processing.set(false);
      inputEl.value = '';
    }
  }
}
