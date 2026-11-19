import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  ReportsApiService,
  TemplateActivityReport,
  TemplateActivityRow,
  TemplateHistoryItem,
  TemplateKind,
  TemplateScope,
} from '../../reports-services/reports-api.service';

/** Height in px of the tallest month bar. */
const CHART_HEIGHT = 150;
/** Width in px of the longest "edits" bar in the templates table. */
const EDIT_BAR_WIDTH = 140;

/**
 * Template Version Tracking (Configuration). How often Excel and PPT report
 * templates are created and edited, per month, per template and per member.
 */
@Component({
  selector: 'app-reports-template-activity',
  imports: [FormsModule, PageHeader, Btn, Spinner],
  templateUrl: './reports-template-activity.component.html',
  styleUrl: './reports-template-activity.component.scss',
})
export class ReportsTemplateActivityComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly report = signal<TemplateActivityReport | null>(null);

  protected fy: number | null = null;
  protected scope: TemplateScope = 'global';
  protected readonly kind = signal<TemplateKind>('all');
  protected readonly kinds: { value: TemplateKind; label: string }[] = [
    { value: 'all', label: 'All' },
    { value: 'excel', label: 'Excel' },
    { value: 'ppt', label: 'PPT' },
  ];

  protected readonly selected = signal<TemplateActivityRow | null>(null);
  protected readonly history = signal<TemplateHistoryItem[]>([]);
  protected readonly historyLoading = signal(false);

  protected readonly rows = computed(() => {
    const rows = this.report()?.templates ?? [];
    const kind = this.kind();
    if (kind === 'all') {
      return rows;
    }
    return rows.filter((row) => row.type === (kind === 'excel' ? 'Excel' : 'PPT'));
  });

  private readonly maxEdits = computed(() =>
    Math.max(1, ...(this.report()?.templates ?? []).map((row) => row.edits)),
  );

  private readonly maxMonth = computed(() =>
    Math.max(1, ...(this.report()?.months ?? []).map((m) => m.total)),
  );

  /** Index range of the months before tracking started, for the chart note. */
  protected readonly noHistoryCount = computed(
    () => (this.report()?.months ?? []).filter((m) => m.no_history).length,
  );

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.templateActivity({ fy: this.fy ?? undefined, scope: this.scope }).subscribe({
      next: (res) => {
        this.report.set(res);
        this.fy = res.fy;
        this.loading.set(false);
        const keep = this.selected();
        const match = keep
          ? res.templates.find((r) => r.id === keep.id && r.entity_type === keep.entity_type)
          : undefined;
        this.select(match ?? res.templates[0] ?? null);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load template activity.');
      },
    });
  }

  protected select(row: TemplateActivityRow | null): void {
    this.selected.set(row);
    this.history.set([]);
    if (!row) {
      return;
    }
    this.historyLoading.set(true);
    this.api.templateActivityHistory(row.entity_type, row.id, this.scope).subscribe({
      next: (res) => {
        this.history.set(res.items);
        this.historyLoading.set(false);
      },
      error: () => this.historyLoading.set(false),
    });
  }

  protected isSelected(row: TemplateActivityRow): boolean {
    const current = this.selected();
    return !!current && current.id === row.id && current.entity_type === row.entity_type;
  }

  protected barHeight(count: number): number {
    return Math.round((count / this.maxMonth()) * CHART_HEIGHT);
  }

  protected editBarWidth(edits: number): number {
    return Math.max(edits ? 4 : 0, Math.round((edits / this.maxEdits()) * EDIT_BAR_WIDTH));
  }

  protected historyTag(item: TemplateHistoryItem): string {
    if (item.action === 'delete') {
      return 'Deleted';
    }
    if (item.same_session) {
      return 'Same session';
    }
    return item.counted ? 'Counted' : 'Not counted';
  }

  /** CSV of the templates and members tables; opens in Excel. */
  protected download(): void {
    const data = this.report();
    if (!data) {
      return;
    }
    const lines: (string | number)[][] = [
      [`Template Version Tracking — ${data.fy_label} — ${this.scopeLabel()}`],
      [],
      ['Template', 'Type', 'Edits', 'New', 'Created on', 'Last updated', 'Last updated by', 'Status'],
      ...data.templates.map((r) => [
        r.name,
        r.type,
        r.edits,
        r.new,
        r.created_on,
        r.last_updated,
        r.last_updated_by,
        r.status,
      ]),
      [],
      ['Member', 'Excel edits', 'PPT edits', 'New', 'Total', 'Share %', 'Last active'],
      ...data.members.map((m) => [
        m.name,
        m.excel_edits,
        m.ppt_edits,
        m.new,
        m.total,
        m.share_pct,
        m.last_active,
      ]),
    ];
    const csv = lines
      .map((line) => line.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(','))
      .join('\r\n');
    const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' });
    this.api.saveBlob(blob, `Template Version Tracking ${data.fy_label}.csv`);
  }

  protected scopeLabel(): string {
    return this.scope === 'global' ? 'Global only' : 'All (incl. personal)';
  }
}
