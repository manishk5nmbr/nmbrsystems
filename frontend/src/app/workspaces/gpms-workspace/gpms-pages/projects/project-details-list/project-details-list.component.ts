import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ProjectMockService } from '../../../gpms-services/project-mock.service';
import { Btn } from '../../../../../shared/components/btn/btn';
import { DataTable, TableColumn } from '../../../../../shared/components/data-table/data-table';
import { PageHeader } from '../../../../../shared/components/page-header/page-header';
import { Project } from '../../../gpms-models/project.model';

type ProjectRow = Project & { sno: number };

@Component({
  selector: 'app-project-details-list',
  imports: [PageHeader, DataTable, Btn, RouterLink],
  templateUrl: './project-details-list.component.html',
  styleUrl: './project-details-list.component.scss',
})
export class ProjectDetailsListComponent {
  private readonly projectService = inject(ProjectMockService);

  protected readonly searchQuery = signal('');

  protected readonly columns: TableColumn<ProjectRow>[] = [
    { key: 'sno', label: 'S No.', mobileHidden: true },
    {
      key: 'projectCode',
      label: 'Project ID',
      type: 'link',
      linkRoute: (r) => `/projects/${r.id}`,
    },
    { key: 'projectName', label: 'Project Name' },
    { key: 'taAmount', label: 'TA Amount', type: 'currency' },
    { key: 'currentStatus', label: 'Status', type: 'status' },
    { key: 'createdAt', label: 'Created', type: 'date', mobileHidden: true },
  ];

  protected readonly rows = this.projectService.getProjects().map((p, i) => ({ ...p, sno: i + 1 }));
}
