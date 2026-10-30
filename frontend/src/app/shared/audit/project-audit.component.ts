import { Component, OnInit, signal } from '@angular/core';
import { CommonModule,Location } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Spinner } from '../components/spinner/spinner';
import {
  ProjectAudit,
  ProjectAuditFilters,
  ProjectAuditResponse,
  ReportProjectAuditService,
} from '../../workspaces/reports-workspace/reports-services/report-project-audit.service';

@Component({
  selector: 'app-record-audit',
  imports: [CommonModule, FormsModule, Spinner],
  templateUrl: './project-audit.component.html',
  styleUrls: ['./project-audit.component.scss']
})

export class ProjectAuditComponent implements OnInit {

  columnMap: Record<string, string> = {
    'id':'SL. NO',
    'action':'ACTION',
    'columns':'COLUMNS',
    'new_columns_val':'NEW VALUES',
    'old_columns_val':'OLD VALUES',
    'updated_on':'UPDATED ON',
    'updated_by':'UPDATED BY'
  };

  page = 1;
  limit = 50;
  pageSize = 50;
  sortBy = 'updated_on';
  sortOrder: 'asc' | 'desc' = 'desc';

  filters: ProjectAuditFilters = {
    columns:'',
    action: '',
    limit: 50,
    page:1,
    sort_by: 'updated_on',
    sort_order:'asc',
  };

  items = signal<ProjectAudit[]>([]);
  columns = signal<string[]>([]);
  count = signal(0);
  loading = signal(false);
  errorMessage = signal('');
  currentPage = signal(1);
  
  constructor(private reportProjectAuditService: ReportProjectAuditService, private location: Location) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.errorMessage.set('');

    const requestFilters: ProjectAuditFilters = {
      columns:this.filters.columns,
      action: this.filters.action,
      page: this.currentPage(),
      limit: this.pageSize,
      sort_by: this.sortBy,
      sort_order: this.sortOrder,
    };

    this.reportProjectAuditService
      .projectAuditList(requestFilters)
      .subscribe({
        next: (response: ProjectAuditResponse) => {
          const items = response.items ?? [];
          
          this.items.set(items);
          this.count.set(response.count ?? 0);
          this.columns.set(items.length ? Object.keys(items[0]) : []);
          this.loading.set(false);
        },
        error: (error) => {
          this.errorMessage.set(
            error?.error?.error || 'Could not load the audit records.'
          );
          this.items.set([]);
          this.columns.set([]);
          this.count.set(0);
          this.loading.set(false);
        },
      });
  }
    
  getColumnValue(item: ProjectAudit, column: string): unknown {
    if (column in item) {
      return item[column as keyof ProjectAudit];
    }
    return '';
  }

  formatValue(value: unknown): string {
    if (value == null) {
      return '';
    }

    return typeof value === 'object' ? JSON.stringify(value) : String(value);
  }

  formatColumn(column: string): string {
    return column.replace(/_/g, ' ').toUpperCase();
  }

  get totalPages(): number {
    return Math.ceil(this.count() / this.pageSize);
  }

  nextPage(): void {
    if (this.currentPage() < this.totalPages) {
      this.currentPage.update((page) => page + 1);
      this.load();
    }
  }

  previousPage(): void {
    if (this.currentPage() > 1) {
      this.currentPage.update((page) => page - 1);
      this.load();
    }
  }

  clearFilters(): void {
    this.filters = {
      columns:'',
      action: '',
      sort_by: 'updated_on',
      sort_order: 'asc',
      page: 1,
      limit: 50,
    };
    this.pageSize = 50;
    this.currentPage.set(1);
    this.load();
  }

  sort(column: string): void {

    if (this.sortBy === column) {
      this.sortOrder = this.sortOrder === 'asc' ? 'desc' : 'asc';
    } else {
      this.sortBy = column;
      this.sortOrder = 'asc';
    }

    this.currentPage.set(1);
    this.load();
  }

  applyFilters(): void {
    this.pageSize = this.filters.limit ?? 50;
    this.currentPage.set(1);
    this.load();
  }

  goBack(): void {
    this.location.back();
  }
}