import { Routes } from '@angular/router';
import { AdminLayoutComponent } from './layouts/admin-layout/admin-layout.component';
import { InternalAdminLayoutComponent } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.component';
import { INTERNAL_ADMIN_ROUTES } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes';
import { ChooserLayoutComponent } from './layouts/chooser-layout/chooser-layout.component';
import { LoginComponent } from './workspaces/gpms-workspace/gpms-pages/login/login.component';
import { ForgetPasswordComponent } from './workspaces/gpms-workspace/gpms-pages/forgetPassword/forgetPassword.component';
import { ResetPasswordComponent } from './workspaces/gpms-workspace/gpms-pages/forgetPassword/resetPassword/resetPassword.component';
import { HomeComponent } from './workspaces/home/home.component';
import { ManageTeamComponent } from './workspaces/gpms-workspace/gpms-pages/manage-team/manage-team.component';
import {
  adminGuard,
  authGuard,
  passwordResetGuard,
  workspaceGuard,
} from './workspaces/gpms-workspace/gpms-services/auth.guard';
import { AccountComponent } from './workspaces/home/account.component';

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
        children: [{ path: '', component: HomeComponent }],
      },
      {
        path: 'account',
        component: ChooserLayoutComponent,
        children: [{ path: '', component: AccountComponent }],
      },
      {
        path: 'manage-team',
        component: ChooserLayoutComponent,
        canActivate: [adminGuard],
        children: [{ path: '', component: ManageTeamComponent }],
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
