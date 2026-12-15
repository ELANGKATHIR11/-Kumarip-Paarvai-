import {Injectable, inject} from '@angular/core';
import {createApiClient, type LiveApiClient} from '@kkh25/shared-core';
import {environment} from '../../environments/environment';
import {AuthService} from './auth.service';

@Injectable({providedIn: 'root'})
export class ApiService {
  private readonly authSvc = inject(AuthService);

  readonly apiBaseUrl = environment.apiBaseUrl;

  readonly client: LiveApiClient = createApiClient({
    apiBaseUrl: environment.apiBaseUrl,
    getAccessToken: () => this.authSvc.getAccessToken(),
    onRefreshToken: () => this.authSvc.refreshAccessToken(),
  });
}
