import { Routes } from '@angular/router';
import { AdminLayoutComponent } from './layouts/admin-layout/admin-layout.component';
import { InternalAdminLayoutComponent } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.component';
import { INTERNAL_ADMIN_ROUTES } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes';
import { LoginComponent } from './workspaces/gpms-workspace/gpms-pages/login/login.component';
import { ResetPasswordComponent } from './workspaces/gpms-workspace/gpms-pages/forgetPassword/resetPassword/resetPassword.component';

export const routes: Routes =
  [
    {
      path: '',
      component: AdminLayoutComponent,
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
      path: 'reset-password',
      component: ResetPasswordComponent,
    },
  ];

