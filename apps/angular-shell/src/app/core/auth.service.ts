import {Injectable, computed, signal} from '@angular/core';
import {
  createApiClient,
  type AuthLoginPayload,
  type AuthUser,
  type LiveApiClient,
  type TenantSummary,
  type UserRole,
} from '@kkh25/shared-core';
import {environment} from '../../environments/environment';

@Injectable({providedIn: 'root'})
export class AuthService {
  /**
   * RS256 access token is held strictly in JS memory (never localStorage or sessionStorage).
   * Session persistence relies exclusively on the HttpOnly; SameSite=Strict refresh cookie.
   */
  private accessToken: string | null = null;
  private inflightRefresh: Promise<string | null> | null = null;
  private bootstrapPromise: Promise<void> | null = null;

  private readonly authClient: LiveApiClient = createApiClient({
    apiBaseUrl: environment.apiBaseUrl,
    getAccessToken: () => this.accessToken,
  });

  readonly user = signal<AuthUser | null>(null);
  readonly authReady = signal<boolean>(false);
  readonly isAuthenticated = computed<boolean>(() => this.user() !== null && this.accessToken !== null);
  readonly role = computed<UserRole | null>(() => this.user()?.role ?? null);
  readonly tenantId = computed<string | null>(() => this.user()?.tenantId ?? null);
  readonly assignedBlockCode = computed<string | null>(() => this.user()?.assignedBlockCode ?? null);

  getAccessToken(): string | null {
    return this.accessToken;
  }

  /**
   * Attempts silent session recovery on app boot via HttpOnly refresh cookie + /api/v1/auth/me.
   */
  bootstrapSession(): Promise<void> {
    if (this.bootstrapPromise) return this.bootstrapPromise;
    this.bootstrapPromise = (async () => {
      try {
        const token = await this.refreshAccessToken();
        if (token) {
          const verifiedUser = await this.authClient.getCurrentUser();
          this.user.set(verifiedUser);
        }
      } catch {
        this.clearSessionState();
      } finally {
        this.authReady.set(true);
      }
    })();
    return this.bootstrapPromise;
  }

  async listPublicTenants(): Promise<TenantSummary[]> {
    return this.authClient.getPublicTenants();
  }

  async login(payload: AuthLoginPayload): Promise<AuthUser> {
    const res = await this.authClient.login(payload);
    this.accessToken = res.accessToken;
    try {
      const verified = await this.authClient.getCurrentUser();
      this.user.set(verified);
      this.authReady.set(true);
      return verified;
    } catch {
      this.user.set(res.user);
      this.authReady.set(true);
      return res.user;
    }
  }

  async refreshAccessToken(): Promise<string | null> {
    if (!this.inflightRefresh) {
      this.inflightRefresh = (async () => {
        try {
          const res = await this.authClient.refreshSession();
          this.accessToken = res.accessToken;
          if (res.user) {
            this.user.set(res.user);
          }
          return res.accessToken;
        } catch {
          this.clearSessionState();
          return null;
        } finally {
          this.inflightRefresh = null;
        }
      })();
    }
    return this.inflightRefresh;
  }

  async logout(): Promise<void> {
    try {
      if (this.accessToken) {
        await this.authClient.logout();
      }
    } catch {
      // Clear local memory state even if backend logout fails
    } finally {
      this.clearSessionState();
    }
  }

  private clearSessionState(): void {
    this.accessToken = null;
    this.user.set(null);
  }
}
