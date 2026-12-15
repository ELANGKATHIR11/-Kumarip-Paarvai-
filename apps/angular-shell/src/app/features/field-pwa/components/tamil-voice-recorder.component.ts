import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {LanguageService} from '../../../core/language.service';

interface BrowserSpeechRecognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: {results: ArrayLike<ArrayLike<{transcript: string}>>}) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

@Component({
  selector: 'kkh-tamil-voice-recorder',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-bold text-slate-900">
          {{ langSvc.dict().field.step2Title }}
        </h2>
        <button
          type="button"
          (click)="toggleVoiceRecording()"
          [class]="
            recording()
              ? 'bg-red-600 text-white hover:bg-red-700'
              : 'bg-[#0F4C5C] text-white hover:bg-[#0B3945]'
          "
          class="rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C]"
        >
          {{
            recording()
              ? langSvc.dict().field.stopVoiceBtn
              : langSvc.dict().field.startVoiceBtn
          }}
        </button>
      </div>

      @if (unsupportedNotice()) {
        <p class="mb-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {{ langSvc.dict().field.voiceUnsupported }}
        </p>
      }

      <label for="field-voice-textarea" class="sr-only">
        {{ langSvc.dict().field.voicePlaceholder }}
      </label>
      <textarea
        id="field-voice-textarea"
        rows="3"
        [ngModel]="note()"
        (ngModelChange)="noteChanged.emit($event)"
        [placeholder]="langSvc.dict().field.voicePlaceholder"
        class="w-full rounded-lg border border-slate-300 p-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F4C5C] focus:outline-none focus:ring-2 focus:ring-[#0F4C5C]/25"
      ></textarea>
    </section>
  `,
})
export class TamilVoiceRecorderComponent implements OnDestroy {
  readonly langSvc = inject(LanguageService);

  readonly note = input<string>('');
  readonly noteChanged = output<string>();

  readonly recording = signal<boolean>(false);
  readonly unsupportedNotice = signal<boolean>(false);

  private recognition: BrowserSpeechRecognition | null = null;

  toggleVoiceRecording(): void {
    if (this.recording()) {
      this.stopRecording();
      return;
    }

    const speechWindow = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const SpeechCtor = speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;

    if (!SpeechCtor) {
      this.unsupportedNotice.set(true);
      return;
    }

    this.unsupportedNotice.set(false);
    const rec = new SpeechCtor();
    rec.lang = 'ta-IN';
    rec.continuous = false;
    rec.interimResults = false;

    rec.onresult = (event) => {
      const segments: string[] = [];
      for (let i = 0; i < event.results.length; i++) {
        const transcript = event.results[i]?.[0]?.transcript?.trim();
        if (transcript) segments.push(transcript);
      }
      if (segments.length > 0) {
        const merged = [this.note().trim(), segments.join(' ')].filter(Boolean).join(' ');
        this.noteChanged.emit(merged);
      }
    };

    rec.onerror = () => {
      this.recording.set(false);
    };

    rec.onend = () => {
      this.recording.set(false);
    };

    this.recognition = rec;
    this.recording.set(true);
    try {
      rec.start();
    } catch {
      this.recording.set(false);
      this.unsupportedNotice.set(true);
    }
  }

  private stopRecording(): void {
    try {
      this.recognition?.stop();
    } catch {
      // Ignore stop errors
    }
    this.recording.set(false);
  }

  ngOnDestroy(): void {
    this.stopRecording();
  }
}
