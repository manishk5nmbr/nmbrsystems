import { Routes } from '@angular/router';
import { ReportsHubComponent } from './reports-pages/hub/reports-hub.component';
import { ReportsIngestComponent } from './reports-pages/ingest/reports-ingest.component';
import { ReportsFinancialComponent } from './reports-pages/financial/reports-financial.component';
import { ReportsProgressComponent } from './reports-pages/progress/reports-progress.component';
import { ReportsProjectsComponent } from './reports-pages/projects/reports-projects.component';
import { ReportsInteractiveComponent } from './reports-pages/interactive/reports-interactive.component';
import { ReportsAbstractComponent } from './reports-pages/abstract/reports-abstract.component';
import { ReportsR1Component } from './reports-pages/r1/reports-r1.component';

export const REPORTS_ROUTES: Routes = [
  { path: '', component: ReportsHubComponent },
  { path: 'ingest', redirectTo: '/reports/ingest/import', pathMatch: 'full' },
  { path: 'ingest/fields', redirectTo: '/reports/ingest/fields/districts', pathMatch: 'full' },
  { path: 'ingest/fields/:kind', component: ReportsIngestComponent },
  { path: 'ingest/:tab', component: ReportsIngestComponent },
  { path: 'districts', component: ReportsProjectsComponent },
  { path: 'progress', component: ReportsProgressComponent },
  { path: 'financial', component: ReportsFinancialComponent },
  { path: 'projects', redirectTo: 'districts', pathMatch: 'full' },
  { path: 'interactive', component: ReportsInteractiveComponent },
  { path: 'abstract', component: ReportsAbstractComponent },
  { path: 'generate', redirectTo: 'generate/R1', pathMatch: 'full' },
  { path: 'generate/ABS', redirectTo: '/reports/abstract', pathMatch: 'full' },
  { path: 'generate/:code', component: ReportsR1Component },
];
