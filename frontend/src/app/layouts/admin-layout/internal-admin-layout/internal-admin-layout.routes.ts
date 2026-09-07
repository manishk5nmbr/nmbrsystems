import { Routes } from '@angular/router';
import { REPORTS_ROUTES } from '../../../workspaces/reports-workspace/reports.routes';

export const INTERNAL_ADMIN_ROUTES: Routes = [{ path: 'reports', children: REPORTS_ROUTES }];
