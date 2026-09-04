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


