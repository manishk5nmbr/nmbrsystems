import { Routes } from '@angular/router';
import { DashboardComponent } from '../../../workspaces/gpms-workspace/gpms-pages/dashboard/dashboard.component';
import { PlaceholderPageComponent } from '../../../workspaces/gpms-workspace/gpms-pages/placeholder/placeholder-page.component';
import { ProjectCreateComponent } from '../../../workspaces/gpms-workspace/gpms-pages/projects/project-create/project-create.component';
import { ProjectDetailsListComponent } from '../../../workspaces/gpms-workspace/gpms-pages/projects/project-details-list/project-details-list.component';
import { ProjectInfoListComponent } from '../../../workspaces/gpms-workspace/gpms-pages/projects/project-info-list/project-info-list.component';
import { WorkTrackerComponent } from '../../../workspaces/gpms-workspace/gpms-pages/work-tracker/work-tracker.component';
import { ManageTeamComponent } from '../../../workspaces/gpms-workspace/gpms-pages/manage-team/manage-team.component';

export const INTERNAL_ADMIN_ROUTES: Routes = [
  { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
  { path: 'dashboard', component: DashboardComponent },
  { path: 'projects', component: ProjectDetailsListComponent },
  { path: 'projects/create', component: ProjectCreateComponent },
  { path: 'projects/info', component: ProjectInfoListComponent },
  {
    path: 'projects/start',
    component: PlaceholderPageComponent,
    data: { title: 'Project Start Details List', subtitle: 'Projects ready for work start' },
  },
  { path: 'work-tracker', component: WorkTrackerComponent },
  {
    path: 'bills',
    component: PlaceholderPageComponent,
    data: { title: 'Bills List', subtitle: 'Part bills and final bills' },
  },
  {
    path: 'field-reports',
    component: PlaceholderPageComponent,
    data: { title: 'Field Reports', subtitle: 'FR module' },
  },
  {
    path: 'hindrances',
    component: PlaceholderPageComponent,
    data: { title: 'Hindrance Register', subtitle: 'Track project hindrances' },
  },
  {
    path: 'gallery',
    component: PlaceholderPageComponent,
    data: { title: 'Images Gallery', subtitle: 'Project and progress images' },
  },
  {
    path: 'documents',
    component: PlaceholderPageComponent,
    data: { title: 'Documents', subtitle: 'Project document repository' },
  },
  {
    path: 'milestones',
    component: PlaceholderPageComponent,
    data: { title: 'Milestone', subtitle: 'Project milestones' },
  },
  {
    path: 'fit',
    component: PlaceholderPageComponent,
    data: { title: 'FIT', subtitle: 'FIT module' },
  },
  { path: 'manage-team', component: ManageTeamComponent },
];
