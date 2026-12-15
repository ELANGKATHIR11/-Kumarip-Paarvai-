import {inject} from '@angular/core';
import {Router, type CanActivateFn} from '@angular/router';
import {AuthService} from './auth.service';

export const authGuard: CanActivateFn = async (_route, state) => {
  const authSvc = inject(AuthService);
  const router = inject(Router);

  if (!authSvc.authReady()) {
    await authSvc.bootstrapSession();
  }

  if (authSvc.isAuthenticated()) {
    return true;
  }

  return router.createUrlTree(['/login'], {
    queryParams: state.url && state.url !== '/login' ? {returnUrl: state.url} : undefined,
  });
};
