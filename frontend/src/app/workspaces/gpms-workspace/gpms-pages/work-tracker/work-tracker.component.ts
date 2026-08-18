import { CurrencyPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ProjectMockService } from '../../gpms-services/project-mock.service';
import { DataTable, TableColumn } from '../../../../shared/components/data-table/data-table';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Project } from '../../gpms-models/project.model';

type TrackerRow = Project & { areas: string; progressLabel: string };

@Component({
  selector: 'app-work-tracker',
  imports: [PageHeader, DataTable, RouterLink, CurrencyPipe],
  templateUrl: './work-tracker.component.html',
  styleUrl: './work-tracker.component.scss',
})
export class WorkTrackerComponent {
  private readonly projectService = inject(ProjectMockService);

  protected readonly columns: TableColumn<TrackerRow>[] = [
    {
      key: 'projectCode',
      label: 'Project ID',
      type: 'link',
      linkRoute: (r) => `/projects/${r.id}`,
    },
    { key: 'projectName', label: 'Project Name' },
    { key: 'areas', label: 'Areas', mobileHidden: true },
    { key: 'progressLabel', label: 'Progress %' },
    { key: 'agreementAmount', label: 'Agreement Amount', type: 'currency', mobileHidden: true },
    { key: 'employer', label: 'Employer', mobileHidden: true },
    { key: 'departmentName', label: 'Department', mobileHidden: true },
  ];

  protected readonly rows: TrackerRow[] = this.projectService
    .getProjects()
    .filter((p) => ['in_progress', 'ready_to_start', 'completed'].includes(p.currentStatus))
    .map((p) => ({
      ...p,
      areas: [p.districtName, p.blockName, p.locality].filter(Boolean).join(' · '),
      progressLabel: `${p.physicalProgressPercent}%`,
    }));
}
