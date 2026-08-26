import { Routes } from '@angular/router';
import { AdminLayoutComponent } from './layouts/admin-layout/admin-layout.component';
import { InternalAdminLayoutComponent } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.component';
import { INTERNAL_ADMIN_ROUTES } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes';
import { LoginComponent } from './workspaces/gpms-workspace/gpms-pages/login/login.component';
import { ForgetPasswordComponent } from './workspaces/gpms-workspace/gpms-pages/forgetPassword/forgetPassword.component';
import { ResetPasswordComponent } from './workspaces/gpms-workspace/gpms-pages/forgetPassword/resetPassword/resetPassword.component';
import { authGuard } from './workspaces/gpms-workspace/gpms-services/auth.guard';

export const routes: Routes =
  [
    {
      path: '',
      component: AdminLayoutComponent,
      canActivate: [authGuard],
      children: [
        {
          path: '',
          component: InternalAdminLayoutComponent,
          children: INTERNAL_ADMIN_ROUTES,
        },
      ],
    },
    {
      path: 'login',
      component: LoginComponent,
    },
    {
      path: 'forgot-password',
      component: ForgetPasswordComponent,
    },
    {
      path: 'reset-password',
      component: ResetPasswordComponent,
    },
  ];

