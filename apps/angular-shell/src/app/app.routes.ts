import type {Routes} from '@angular/router';
import {authGuard} from './core/auth.guard';
import {roleGuard} from './core/role.guard';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    redirectTo: 'dashboard',
  },
  {
    path: 'login',
    loadComponent: () =>
      import('./features/auth/login.component').then((m) => m.LoginComponent),
  },
  {
    path: 'dashboard',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/gis-host/gis-dashboard-host.component').then(
        (m) => m.GisDashboardHostComponent
      ),
  },
  {
    path: 'field',
    canActivate: [authGuard, roleGuard(['DRDA_ADMIN', 'BLOCK_ENGINEER', 'FIELD_STAFF'])],
    loadComponent: () =>
      import('./features/field-pwa/field-pwa.component').then((m) => m.FieldPwaComponent),
  },
  {
    path: 'asset/:qrToken',
    loadComponent: () =>
      import('./features/citizen-qr/citizen-qr.component').then((m) => m.CitizenQrComponent),
  },
  {
    path: 'reports',
    canActivate: [authGuard, roleGuard(['DRDA_ADMIN', 'BLOCK_ENGINEER'])],
    loadComponent: () =>
      import('./features/reports/reports.component').then((m) => m.ReportsComponent),
  },
  {
    path: '**',
    redirectTo: 'dashboard',
  },
];
