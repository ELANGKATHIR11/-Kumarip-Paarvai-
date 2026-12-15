import {Injectable, computed, signal} from '@angular/core';

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{outcome: 'accepted' | 'dismissed'; platform: string}>;
}

@Injectable({providedIn: 'root'})
export class PwaInstallService {
  private readonly deferredPrompt = signal<BeforeInstallPromptEvent | null>(null);
  readonly isInstalled = signal<boolean>(this.detectInstalled());
  readonly isIOS = signal<boolean>(this.detectIOS());
  readonly isOnline = signal<boolean>(
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
  readonly showIosModal = signal<boolean>(false);

  readonly canPromptInstall = computed(() => !this.isInstalled() && this.deferredPrompt() !== null);
  readonly showInstallButton = computed(
    () => !this.isInstalled() && (this.deferredPrompt() !== null || this.isIOS())
  );

  constructor() {
    if (typeof window === 'undefined') return;

    window.addEventListener('beforeinstallprompt', (event: Event) => {
      event.preventDefault();
      this.deferredPrompt.set(event as BeforeInstallPromptEvent);
    });

    window.addEventListener('appinstalled', () => {
      this.isInstalled.set(true);
      this.deferredPrompt.set(null);
    });

    window.addEventListener('online', () => this.isOnline.set(true));
    window.addEventListener('offline', () => this.isOnline.set(false));
  }

  async triggerInstall(): Promise<void> {
    const promptEvent = this.deferredPrompt();
    if (promptEvent) {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      if (choice.outcome === 'accepted') {
        this.isInstalled.set(true);
      }
      this.deferredPrompt.set(null);
      return;
    }

    if (this.isIOS()) {
      this.showIosModal.set(true);
    }
  }

  closeIosModal(): void {
    this.showIosModal.set(false);
  }

  private detectInstalled(): boolean {
    if (typeof window === 'undefined') return false;
    const standaloneMatch = window.matchMedia?.('(display-mode: standalone)')?.matches ?? false;
    const iosStandalone = Boolean(
      (window.navigator as Navigator & {standalone?: boolean}).standalone
    );
    return standaloneMatch || iosStandalone;
  }

  private detectIOS(): boolean {
    if (typeof navigator === 'undefined') return false;
    return /iphone|ipad|ipod/i.test(navigator.userAgent);
  }
}
