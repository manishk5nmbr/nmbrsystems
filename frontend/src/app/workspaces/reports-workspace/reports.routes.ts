import { Routes } from '@angular/router';
import { adminGuard, reportsModuleGuard, suGuard } from '../gpms-workspace/gpms-services/auth.guard';
import { ProjectAuditComponent } from '../../shared/audit/project-audit.component';
import { AAVarianceAgreementComponent } from './reports-pages/aa-variance-agreement-dashboard/aa-variance-agreement.component';


export const REPORTS_ROUTES: Routes = [
  {
    path: '',
    loadComponent: () =>
      import('./reports-pages/hub/reports-hub.component').then((m) => m.ReportsHubComponent),
    canActivate: [reportsModuleGuard],
    data: { module: 'dashboard' },
  },
  {
    path: 'scheme-dashboard',
    loadComponent: () =>
      import('./reports-pages/scheme-dashboard/scheme-dashboard.component').then(
        (m) => m.SchemeDashboardComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'dashboard' },
  },
  {
    path: 'amount-brackets',
    loadComponent: () =>
      import('./reports-pages/amount-brackets/amount-brackets.component').then(
        (m) => m.AmountBracketsComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'dashboard' },
  },
  // TODO(extension-analytics): Under development, so the route is disabled and the page
  // cannot be opened. The API (extension-analytics/) is already deployed. Enable this
  // route together with the menu item in navigation.config.ts once the planned
  // enhancements are done.
  // {
  //   path: 'extension-analytics',
  //   loadComponent: () =>
  //     import('./reports-pages/extension-analytics/extension-analytics.component').then(
  //       (m) => m.ExtensionAnalyticsComponent,
  //     ),
  //   canActivate: [reportsModuleGuard],
  //   data: { module: 'dashboard' },
  // },
  {
    path: 'aa-variance-agreement-dashboard',
    loadComponent: () =>
      import(
        './reports-pages/aa-variance-agreement-dashboard/aa-variance-agreement.component'
      ).then(
        (m) => m.AAVarianceAgreementComponent
      ),
    canActivate: [adminGuard],
  },
  { path: 'ingest', redirectTo: '/reports/ingest/import', pathMatch: 'full' },
  { path: 'ingest/fields', redirectTo: '/reports/ingest/fields/districts', pathMatch: 'full' },
  {
    path: 'ingest/fields/:kind',
    loadComponent: () =>
      import('./reports-pages/ingest/reports-ingest.component').then((m) => m.ReportsIngestComponent),
    canActivate: [reportsModuleGuard],
    data: { module: 'ingest' },
  },
  {
    path: 'ingest/:tab',
    loadComponent: () =>
      import('./reports-pages/ingest/reports-ingest.component').then((m) => m.ReportsIngestComponent),
    canActivate: [reportsModuleGuard],
    data: { module: 'ingest' },
  },
  { path: 'districts', redirectTo: 'register', pathMatch: 'full' },
  { path: 'districts/:projectId/stages', redirectTo: 'register/:projectId/stages' },
  {
    path: 'register',
    loadComponent: () =>
      import('./reports-pages/projects/reports-project-master.component').then(
        (m) => m.ReportsProjectMasterComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'projects' },
  },
  {
    path: 'register/:projectId/stages',
    loadComponent: () =>
      import('./reports-pages/projects/project-stages.component').then(
        (m) => m.ProjectStagesComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'projects' },
  },
  { path: 'progress', redirectTo: 'register', pathMatch: 'full' },
  { path: 'financial', redirectTo: 'register', pathMatch: 'full' },
  { path: 'projects', redirectTo: 'register', pathMatch: 'full' },
  {
    path: 'interactive',
    loadComponent: () =>
      import('./reports-pages/interactive/reports-interactive.component').then(
        (m) => m.ReportsInteractiveComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'interactive' },
  },
  {
    path: 'abstract',
    loadComponent: () =>
      import('./reports-pages/abstract/reports-abstract.component').then(
        (m) => m.ReportsAbstractComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'abstract' },
  },
  {
    path: 'presentations',
    loadComponent: () =>
      import('./reports-pages/presentations/reports-presentations.component').then(
        (m) => m.ReportsPresentationsComponent,
      ),
    canActivate: [reportsModuleGuard],
    data: { module: 'presentations' },
  },
  {
    path: 'superset',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-reporting-superset.component').then(
        (m) => m.ReportsReportingSupersetComponent,
      ),
  },
  { path: 'configuration', redirectTo: 'configuration/access', pathMatch: 'full' },
  {
    path: 'configuration/columns',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-config-columns.component').then(
        (m) => m.ReportsConfigColumnsComponent,
      ),
  },
  {
    path: 'configuration/report-downloads',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-report-downloads.component').then(
        (m) => m.ReportsReportDownloadsComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-software-config.component').then(
        (m) => m.ReportsSoftwareConfigComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/agency-list',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-agency-list.component').then(
        (m) => m.ReportsAgencyListComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/agency-types',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-agency-types.component').then(
        (m) => m.ReportsAgencyTypesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/consultant-types',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-consultant-types.component').then(
        (m) => m.ReportsConsultantTypesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/event-types',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-event-types.component').then(
        (m) => m.ReportsEventTypesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/work-types',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-work-types.component').then(
        (m) => m.ReportsWorkTypesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/fact-types',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-fact-types.component').then(
        (m) => m.ReportsFactTypesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/units',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-units.component').then(
        (m) => m.ReportsUnitsComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/issue-categories',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-issue-categories.component').then(
        (m) => m.ReportsIssueCategoriesComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/file-limits',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-file-limits.component').then(
        (m) => m.ReportsFileLimitsComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/amount-brackets',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-amount-brackets.component').then(
        (m) => m.ReportsAmountBracketsComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/software/presentation-logo',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-presentation-logo.component').then(
        (m) => m.ReportsPresentationLogoComponent,
      ),
    canActivate: [suGuard],
  },
  {
    path: 'configuration/agency-list',
    redirectTo: 'configuration/software/agency-list',
    pathMatch: 'full',
  },
  {
    path: 'configuration/agency-types',
    redirectTo: 'configuration/software/agency-types',
    pathMatch: 'full',
  },
  {
    path: 'configuration/template-activity',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-template-activity.component').then(
        (m) => m.ReportsTemplateActivityComponent,
      ),
    canActivate: [adminGuard],
  },
  {
    path: 'configuration/access',
    loadComponent: () =>
      import('./reports-pages/configuration/reports-access-control.component').then(
        (m) => m.ReportsAccessControlComponent,
      ),
    canActivate: [adminGuard],
  },
  {
    path: 'activity-log',
    component: ProjectAuditComponent,
    canActivate: [adminGuard],
  },
  { path: 'generate', redirectTo: 'generate/R1', pathMatch: 'full' },
  { path: 'generate/ABS', redirectTo: '/reports/abstract', pathMatch: 'full' },
  {
    path: 'generate/:code',
    loadComponent: () =>
      import('./reports-pages/r1/reports-r1.component').then((m) => m.ReportsR1Component),
  },
];
