import { Routes } from '@angular/router';

export const INTERNAL_ADMIN_ROUTES: Routes = [
  {
    path: 'reports',
    loadChildren: () =>
      import('../../../workspaces/reports-workspace/reports.routes').then((m) => m.REPORTS_ROUTES),
  },
];
