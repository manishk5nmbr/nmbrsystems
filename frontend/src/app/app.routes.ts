import { Routes } from '@angular/router';
import { AdminLayoutComponent } from './layouts/admin-layout/admin-layout.component';
import { InternalAdminLayoutComponent } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.component';
import { INTERNAL_ADMIN_ROUTES } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes';
import { ChooserLayoutComponent } from './layouts/chooser-layout/chooser-layout.component';
import {
  adminGuard,
  authGuard,
  passwordResetGuard,
  workspaceGuard,
} from './workspaces/gpms-workspace/gpms-services/auth.guard';

export const routes: Routes = [
  {
    path: '',
    component: AdminLayoutComponent,
    canActivate: [authGuard, passwordResetGuard],
    canActivateChild: [passwordResetGuard],
    children: [
      {
        path: '',
        pathMatch: 'full',
        component: ChooserLayoutComponent,
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./workspaces/home/home.component').then((m) => m.HomeComponent),
          },
        ],
      },
      {
        path: 'account',
        component: ChooserLayoutComponent,
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./workspaces/home/account.component').then((m) => m.AccountComponent),
          },
        ],
      },
      {
        path: 'manage-team',
        component: ChooserLayoutComponent,
        canActivate: [adminGuard],
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./workspaces/gpms-workspace/gpms-pages/manage-team/manage-team.component').then(
                (m) => m.ManageTeamComponent,
              ),
          },
        ],
      },
      {
        path: '',
        component: InternalAdminLayoutComponent,
        canActivate: [workspaceGuard],
        children: INTERNAL_ADMIN_ROUTES,
      },
    ],
  },
  {
    path: 'login',
    loadComponent: () =>
      import('./workspaces/gpms-workspace/gpms-pages/login/login.component').then(
        (m) => m.LoginComponent,
      ),
  },
  {
    path: 'forgot-password',
    loadComponent: () =>
      import('./workspaces/gpms-workspace/gpms-pages/forgetPassword/forgetPassword.component').then(
        (m) => m.ForgetPasswordComponent,
      ),
  },
  {
    path: 'reset-password',
    loadComponent: () =>
      import(
        './workspaces/gpms-workspace/gpms-pages/forgetPassword/resetPassword/resetPassword.component'
      ).then((m) => m.ResetPasswordComponent),
  },
];
