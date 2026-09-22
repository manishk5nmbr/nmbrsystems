import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './authService.service';

export const authGuard: CanActivateFn = () => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (authService.isLoggedIn()) {
    return true;
  }

  return router.createUrlTree(['/login']);
};

export const adminGuard: CanActivateFn = () => {
  const authService = inject(AuthService);
  const router = inject(Router);
  if (authService.isAdmin()) {
    return true;
  }
  return router.createUrlTree(['/']);
};

export const suGuard: CanActivateFn = () => {
  const authService = inject(AuthService);
  const router = inject(Router);
  if (authService.isSu()) {
    return true;
  }
  return router.createUrlTree(['/reports']);
};

export const workspaceGuard: CanActivateFn = (_route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  if (!state.url.startsWith('/reports')) {
    return router.createUrlTree(['/']);
  }
  if (!authService.canAccessReports()) {
    return router.createUrlTree(['/']);
  }
  return true;
};

export const passwordResetGuard: CanActivateFn = (_route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  if (authService.mustResetPassword() && !state.url.startsWith('/account')) {
    return router.createUrlTree(['/account']);
  }
  return true;
};

const MODULE_HOME: { module: string; path: string }[] = [
  { module: 'dashboard', path: '/reports' },
  { module: 'projects', path: '/reports/register' },
  { module: 'progress', path: '/reports/progress' },
  { module: 'financial', path: '/reports/financial' },
  { module: 'ingest', path: '/reports/ingest' },
  { module: 'interactive', path: '/reports/interactive' },
  { module: 'abstract', path: '/reports/abstract' },
  { module: 'presentations', path: '/reports/presentations' },
];

export const reportsModuleGuard: CanActivateFn = (route) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  const module = route.data?.['module'] as string | undefined;
  if (!module || authService.hasModule(module)) {
    return true;
  }
  const fallback = MODULE_HOME.find((item) => authService.hasModule(item.module));
  return router.createUrlTree([fallback?.path || '/']);
};


