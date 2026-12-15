import {Injectable, computed, effect, signal} from '@angular/core';
import {getDict, type I18nDict, type Lang} from '@kkh25/shared-core';

const STORAGE_KEY_LANG = 'kkh25_lang_v1';

@Injectable({providedIn: 'root'})
export class LanguageService {
  readonly lang = signal<Lang>(this.readInitialLang());
  readonly dict = computed<I18nDict>(() => getDict(this.lang()));

  constructor() {
    effect(() => {
      const current = this.lang();
      if (typeof document !== 'undefined') {
        document.documentElement.lang = current;
      }
      if (typeof window !== 'undefined') {
        try {
          window.localStorage.setItem(STORAGE_KEY_LANG, current);
        } catch {
          // Ignore storage quota or private mode restrictions
        }
      }
    });
  }

  setLang(next: Lang): void {
    if (this.lang() !== next) {
      this.lang.set(next);
    }
  }

  toggleLang(): void {
    this.lang.set(this.lang() === 'ta' ? 'en' : 'ta');
  }

  private readInitialLang(): Lang {
    if (typeof window === 'undefined') return 'ta';
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY_LANG);
      return saved === 'en' ? 'en' : 'ta';
    } catch {
      return 'ta';
    }
  }
}
