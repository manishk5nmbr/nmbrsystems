import { Component, OnInit, computed, effect, inject, signal, untracked } from '@angular/core';
import { Router } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsDataTabs } from '../data-tabs/reports-data-tabs.component';
import {
  FinancialMonth,
  FinancialOverview,
  FinancialReportRow,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { displayReportDate } from '../../reports-services/reports-date';

@Component({
  selector: 'app-reports-financial',
  imports: [PageHeader, Spinner, ReportsDataTabs],
  templateUrl: './reports-financial.component.html',
  styleUrl: './reports-financial.component.scss',
})
export class ReportsFinancialComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly router = inject(Router);
  private readonly scope = inject(DistrictScopeService);
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => this.load(this.month()));
  });

  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly month = signal('');
  protected readonly group = signal('');
  protected readonly data = signal<FinancialOverview | null>(null);

  protected readonly months = computed(() => this.data()?.months ?? []);
  protected readonly monthMax = computed(() =>
    Math.max(1, ...this.months().map((item) => item.reports)),
  );
  protected readonly groupMax = computed(() =>
    Math.max(1, ...(this.data()?.group_rows ?? []).map((item) => item.reports)),
  );
  protected readonly recent = computed(() => {
    const rows = this.data()?.recent ?? [];
    const group = this.group();
    if (!group) {
      return rows;
    }
    return rows.filter((row) => row.project_group_name.toLowerCase() === group.toLowerCase());
  });
  protected readonly cards = computed(() => {
    const pack = this.data();
    const selected = pack?.selected;
    const totals = pack?.totals;
    return [
      {
        label: 'Bills this month',
        value: selected?.reports ?? 0,
        hint: 'Financial reports with a bill-submitted date in this month.',
      },
      {
        label: 'Bill amount HQ (Cr.)',
        value: selected?.bill_amount_hq || '—',
        hint: 'Sum of Bill Amount Submitted in (HQ) for this month.',
      },
      {
        label: 'Projects billed',
        value: selected?.projects ?? 0,
        hint: 'Distinct projects with a bill in this month.',
      },
      {
        label: 'All-time bill amount',
        value: totals?.bill_amount_hq || '—',
        hint: `All financial reports: ${totals?.reports ?? 0} bills, ${totals?.bill_amount_hq || '—'} Cr. submitted at HQ.`,
      },
    ];
  });

  ngOnInit(): void {
    this.load();
  }

  protected selectMonth(item: FinancialMonth): void {
    if (this.month() === item.key) {
      return;
    }
    this.month.set(item.key);
    this.group.set('');
    this.load(item.key);
  }

  protected selectGroup(name: string): void {
    this.group.set(this.group() === name ? '' : name);
  }

  protected barHeight(item: FinancialMonth): string {
    return `${Math.max(4, (item.reports / this.monthMax()) * 100)}%`;
  }

  protected groupWidth(count: number): string {
    return `${Math.max(4, (count / this.groupMax()) * 100)}%`;
  }

  protected formatDate(value: string): string {
    return displayReportDate(value);
  }

  protected linkLabel(row: FinancialReportRow): string {
    return row.project_name || row.project_group_name || 'Project';
  }

  protected openRow(row: FinancialReportRow): void {
    if (!row.project_id) {
      return;
    }
    void this.router.navigate(['/reports/register'], { queryParams: { id: row.project_id } });
  }

  private load(month = this.month()): void {
    this.loading.set(true);
    this.error.set('');
    this.api.financialOverview(month).subscribe({
      next: (res) => {
        this.data.set(res);
        this.month.set(res.month.key);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load financial reports. Is the API running?');
      },
    });
  }
}
