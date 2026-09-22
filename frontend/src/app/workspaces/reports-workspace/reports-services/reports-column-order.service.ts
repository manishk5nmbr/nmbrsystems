import { Injectable, inject, signal } from '@angular/core';
import { ReportColumnLayout, ReportsApiService } from './reports-api.service';

@Injectable({ providedIn: 'root' })
export class ReportsColumnOrderService {
  private readonly api = inject(ReportsApiService);
  private readonly layouts = signal<Record<string, string[]>>({});
  private readonly hidden = signal<Record<string, string[]>>({});
  private loaded = false;

  constructor() {
    this.reload();
  }

  reload(): void {
    this.api.columnLayouts().subscribe({
      next: (res) => {
        const nextKeys: Record<string, string[]> = {};
        const nextHidden: Record<string, string[]> = {};
        for (const item of res.items || []) {
          nextKeys[item.code] = item.column_keys || [];
          nextHidden[item.code] = item.hidden_keys || [];
        }
        this.layouts.set(nextKeys);
        this.hidden.set(nextHidden);
        this.loaded = true;
      },
    });
  }

  replace(item: ReportColumnLayout): void {
    this.layouts.update((current) => ({ ...current, [item.code]: item.column_keys || [] }));
    this.hidden.update((current) => ({ ...current, [item.code]: item.hidden_keys || [] }));
  }

  keys(code: string): string[] {
    return this.layouts()[code] || [];
  }

  hiddenKeys(code: string): string[] {
    return this.hidden()[code] || [];
  }

  visibleKeys(code: string): string[] {
    const hidden = new Set(this.hiddenKeys(code));
    return this.keys(code).filter((key) => key === 'sl_no' || !hidden.has(key));
  }

  order<T extends { key: string }>(code: string, columns: T[]): T[] {
    const keys = this.keys(code);
    const hidden = new Set(this.hiddenKeys(code));
    const ordered = applyColumnOrder(columns, keys);
    if (!hidden.size) {
      return ordered;
    }
    return ordered.filter((col) => col.key === 'sl_no' || !hidden.has(col.key));
  }
}

export function applyColumnOrder<T extends { key: string }>(columns: T[], keys: string[]): T[] {
  if (!columns.length) {
    return [];
  }
  const lookup = new Map(columns.map((col) => [col.key, col]));
  const ordered: T[] = [];
  const seen = new Set<string>();
  if (lookup.has('sl_no')) {
    ordered.push(lookup.get('sl_no') as T);
    seen.add('sl_no');
  }
  for (const key of keys || []) {
    const col = lookup.get(key);
    if (col && !seen.has(key)) {
      ordered.push(col);
      seen.add(key);
    }
  }
  for (const col of columns) {
    if (!seen.has(col.key)) {
      ordered.push(col);
      seen.add(col.key);
    }
  }
  return ordered;
}
