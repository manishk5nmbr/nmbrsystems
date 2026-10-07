import { Component, OnInit, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  RecordAudit,
  RecordAuditFilters,
  RecordAuditResponse,
  ReportAuditService,
  RestoreAuditResponse,
} from '../../reports-services/report-audit.service';

@Component({
  selector: 'app-record-audit',
  imports: [CommonModule, FormsModule, Spinner],
  templateUrl: './record-audit.component.html',
  styleUrls: ['./record-audit.component.scss']
})

export class RecordAuditComponent implements OnInit {
  filters: RecordAuditFilters = {
    table: '',
    record_id: undefined,
    action: '',
    limit: 50,
  };

  private pageSize = 50;

  items = signal<RecordAudit[]>([]);
  columns = signal<string[]>([]);
  count = signal(0);
  loading = signal(false);
  errorMessage = signal('');
  currentPage = signal(1);

  constructor(private reportAuditService: ReportAuditService) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.errorMessage.set('');

    const requestFilters = {
      ...this.filters,
      limit: this.pageSize,
      page: this.currentPage()
    };

    this.reportAuditService.list(requestFilters).subscribe({
      next: (response: RecordAuditResponse) => {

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

  restoreAudit(auditId: number): void {
    this.reportAuditService.restoreAudit(auditId).subscribe({
      next: (response : RestoreAuditResponse) => {
        console.log('Audit restored successfully:', response);

        // Refresh your audit list
        this.load();
      },
      error: (error:any) => {
        console.error('Restore failed:', error);

        if (error.status === 403) {
          alert('Admin access required');
        } else if (error.status === 404) {
          alert('Audit record not found');
        } else if (error.status === 409) {
          alert(error.error?.error || 'Audit cannot be restored');
        } else {
          alert('Something went wrong while restoring the audit');
        }
      }
    });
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
      table: '',
      record_id: undefined,
      action: '',
      limit: 50,
    };
    this.pageSize = 50;

    this.currentPage.set(1);
    this.load();
  }

  applyFilters(): void {
    this.pageSize = this.filters.limit ?? 50;
    this.currentPage.set(1);
    this.load();
  }
}