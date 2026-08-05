import { Routes } from '@angular/router';
import { AdminLayoutComponent } from './layouts/admin-layout/admin-layout.component';
import { InternalAdminLayoutComponent } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.component';
import { INTERNAL_ADMIN_ROUTES } from './layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes';

export const routes: Routes = [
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
];
