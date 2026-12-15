import {inject} from '@angular/core';
import {Router, type CanActivateFn} from '@angular/router';
import type {UserRole} from '@kkh25/shared-core';
import {AuthService} from './auth.service';

export function roleGuard(allowedRoles: readonly UserRole[]): CanActivateFn {
  return async () => {
    const authSvc = inject(AuthService);
    const router = inject(Router);

    if (!authSvc.authReady()) {
      await authSvc.bootstrapSession();
    }

    const currentRole = authSvc.role();
    if (currentRole && allowedRoles.includes(currentRole)) {
      return true;
    }

    return router.createUrlTree(authSvc.isAuthenticated() ? ['/dashboard'] : ['/login']);
  };
}
