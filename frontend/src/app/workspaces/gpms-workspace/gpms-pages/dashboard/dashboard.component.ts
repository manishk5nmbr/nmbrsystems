import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ProjectMockService } from '../../gpms-services/project-mock.service';
import { DataTable, TableColumn } from '../../../../shared/components/data-table/data-table';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Project } from '../../gpms-models/project.model';

@Component({
  selector: 'app-dashboard',
  imports: [PageHeader, DataTable, RouterLink],
  templateUrl: './dashboard.component.html',
  styleUrl: './dashboard.component.scss',
})
export class DashboardComponent {
  private readonly projectService = inject(ProjectMockService);

  protected readonly projects = this.projectService.getProjects();

  protected readonly stats = {
    total: 0,
    inProgress: 0,
    completed: 0,
    pending: 0,
  };

  constructor() {
    const projects = this.projects;
    this.stats.total = projects.length;
    this.stats.inProgress = projects.filter((p) => p.currentStatus === 'in_progress').length;
    this.stats.completed = projects.filter((p) => p.currentStatus === 'completed').length;
    this.stats.pending = projects.filter((p) =>
      ['registered', 'dpr_pending', 'admin_approval_pending'].includes(p.currentStatus),
    ).length;
  }

  protected readonly recentColumns: TableColumn<Project & { sno: number }>[] = [
    { key: 'sno', label: 'S No.', mobileHidden: true },
    { key: 'projectCode', label: 'Project ID', type: 'link', linkRoute: (r) => `/projects/${r.id}` },
    { key: 'projectName', label: 'Project Name' },
    { key: 'taAmount', label: 'TA Amount', type: 'currency', mobileHidden: true },
    { key: 'currentStatus', label: 'Status', type: 'status' },
  ];

  protected readonly recentRows = this.projects.slice(0, 5).map((p, i) => ({
    ...p,
    sno: i + 1,
  }));
}
