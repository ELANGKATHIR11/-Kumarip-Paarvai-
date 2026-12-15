import {Injectable, signal} from '@angular/core';

export type ToastTone = 'info' | 'success' | 'warning' | 'error';

export interface ToastItem {
  id: string;
  message: string;
  tone: ToastTone;
}

@Injectable({providedIn: 'root'})
export class ToastService {
  readonly toasts = signal<ToastItem[]>([]);

  push(message: string, tone: ToastTone = 'info'): void {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    this.toasts.update((items) => [...items.slice(-3), {id, message, tone}]);

    if (typeof window !== 'undefined') {
      window.setTimeout(() => {
        this.dismiss(id);
      }, 4200);
    }
  }

  dismiss(id: string): void {
    this.toasts.update((items) => items.filter((t) => t.id !== id));
  }
}
