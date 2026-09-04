import { CurrencyPipe, DatePipe } from '@angular/common';
import { Component, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Spinner } from '../spinner/spinner';
import { StatusBadge } from '../status-badge/status-badge';
import { ProjectStatus } from '../../../workspaces/gpms-workspace/gpms-models/project.model';

export interface TableColumn<T> {
  key: keyof T | string;
  label: string;
  type?: 'text' | 'currency' | 'date' | 'status' | 'link' | 'custom';
  linkRoute?: (row: T) => string | null;
  mobileHidden?: boolean;
}

@Component({
  selector: 'app-data-table',
  imports: [CurrencyPipe, DatePipe, RouterLink, StatusBadge, Spinner],
  templateUrl: './data-table.html',
  styleUrl: './data-table.scss',
})
export class DataTable<T extends object> {
  readonly columns = input.required<TableColumn<T>[]>();
  readonly rows = input.required<T[]>();
  readonly emptyMessage = input('No records found.');
  readonly loading = input(false);
  readonly rowKey = input<keyof T>('id' as keyof T);
  readonly clickable = input(false);
  readonly rowClick = output<T>();

  protected cellValue(row: T, col: TableColumn<T>): unknown {
    return row[col.key as keyof T];
  }

  protected asStatus(value: unknown): ProjectStatus {
    return value as ProjectStatus;
  }

  protected linkFor(row: T, col: TableColumn<T>): string | null {
    return col.linkRoute?.(row) ?? null;
  }

  protected onRowClick(row: T): void {
    if (this.clickable()) {
      this.rowClick.emit(row);
    }
  }
}
