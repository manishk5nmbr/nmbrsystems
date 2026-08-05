import { CurrencyPipe, DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ProjectMockService } from '../../../gpms-services/project-mock.service';
import { Project, ProjectStatus, STATUS_LABELS } from '../../../gpms-models/project.model';
import { Btn } from '../../../../../shared/components/btn/btn';
import { StatusBadge } from '../../../../../shared/components/status-badge/status-badge';
import { DataTable, TableColumn } from '../../../../../shared/components/data-table/data-table';
import { PageHeader } from '../../../../../shared/components/page-header/page-header';

type InfoRow = Project & { sno: number; actionLabel: string };

const ACTION_BY_STATUS: Partial<Record<ProjectStatus, string>> = {
  registered: 'UPLOAD BOQ',
  boq_uploaded: 'UPLOAD BOQ',
  boq_submitted: 'ADMINISTRATIVE APPROVAL DETAILS',
  admin_approval_pending: 'ADMINISTRATIVE APPROVAL DETAILS',
  admin_approval_submitted: 'GENERATE DPR DETAILS',
  dpr_pending: 'GENERATE DPR DETAILS',
  dpr_submitted: 'GENERATE LOA DETAILS',
  loa_pending: 'GENERATE LOA DETAILS',
  loa_submitted: 'GENERATE AGREEMENT DETAILS',
  agreement_pending: 'GENERATE AGREEMENT DETAILS',
  agreement_submitted: 'GENERATE TS DETAILS',
  ts_pending: 'GENERATE TS DETAILS',
  ts_submitted: 'GENERATE WORK ORDER DETAILS',
  work_order_pending: 'GENERATE WORK ORDER DETAILS',
  work_order_submitted: 'WORK START',
  ready_to_start: 'WORK START',
  in_progress: 'Work Tracker',
  completed: 'View Details',
  dropped: 'View Details',
};

@Component({
  selector: 'app-project-info-list',
  imports: [PageHeader, DataTable, Btn, RouterLink, DatePipe, CurrencyPipe, StatusBadge],
  templateUrl: './project-info-list.component.html',
  styleUrl: './project-info-list.component.scss',
})
export class ProjectInfoListComponent {
  private readonly projectService = inject(ProjectMockService);

  protected readonly columns: TableColumn<InfoRow>[] = [
    { key: 'sno', label: 'S No.', mobileHidden: true },
    {
      key: 'projectCode',
      label: 'Project ID',
      type: 'link',
      linkRoute: (r) => `/projects/${r.id}`,
    },
    { key: 'projectName', label: 'Project Name' },
    { key: 'createdAt', label: 'Date and Time', type: 'date', mobileHidden: true },
    { key: 'boqAmount', label: 'BOQ Amount', type: 'currency' },
    { key: 'currentStatus', label: 'Status', type: 'status' },
  ];

  protected readonly rows: InfoRow[] = this.projectService.getProjects().map((p, i) => ({
    ...p,
    sno: i + 1,
    actionLabel: ACTION_BY_STATUS[p.currentStatus] ?? 'View Details',
  }));

  protected statusLabel(status: ProjectStatus): string {
    return STATUS_LABELS[status];
  }
}
