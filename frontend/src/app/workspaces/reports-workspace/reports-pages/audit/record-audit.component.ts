import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import {
  RecordAudit,
  RecordAuditFilters,
  RecordAuditResponse,
  ReportAuditService,
  RestoreAuditResponse,
} from '../../reports-services/report-audit.service';

@Component({
  selector: 'app-record-audit',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule
  ],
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

  items: RecordAudit[] = [];
  columns: string[] = [];
  count = 0;
  loading = false;
  error = '';

  constructor(private reportAuditService: ReportAuditService) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading = true;
    this.error = '';

    this.reportAuditService.list(this.filters).subscribe({
      next: (response: RecordAuditResponse) => {
        this.items = response.items ?? [];
        this.count = response.count ?? 0;
        this.columns = this.items.length ? Object.keys(this.items[0]) : [];
        this.loading = false;
      },
      error: () => {
        this.error = 'Could not load the audit records.';
        this.items = [];
        this.columns = [];
        this.count = 0;
        this.loading = false;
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

  clearFilters(): void {
    this.filters = {
      table: '',
      record_id: undefined,
      action: '',
      limit: 50,
    };
    this.load();
  }

  formatValue(value: unknown): string {
    if (value == null) {
      return '';
    }

    return typeof value === 'object' ? JSON.stringify(value) : String(value);
  }
}