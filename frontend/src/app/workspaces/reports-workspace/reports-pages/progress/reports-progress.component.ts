import { Component, OnInit, computed, effect, inject, signal, untracked } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsDataTabs } from '../data-tabs/reports-data-tabs.component';
import {
  ProgressMonth,
  ProgressOverview,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { displayReportDate } from '../../reports-services/reports-date';

@Component({
  selector: 'app-reports-progress',
  imports: [PageHeader, RouterLink, Spinner, ReportsDataTabs],
  templateUrl: './reports-progress.component.html',
  styleUrl: './reports-progress.component.scss',
})
export class ReportsProgressComponent implements OnInit {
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
  protected readonly data = signal<ProgressOverview | null>(null);

  protected readonly months = computed(() => this.data()?.months ?? []);
  protected readonly monthMax = computed(() =>
    Math.max(1, ...this.months().map((item) => item.projects)),
  );
  protected readonly districtMax = computed(() =>
    Math.max(1, ...(this.data()?.districts ?? []).map((item) => item.projects)),
  );
  protected readonly statusMax = computed(() =>
    Math.max(1, ...(this.data()?.statuses ?? []).map((item) => item.count)),
  );
  protected readonly cards = computed(() => {
    const pack = this.data();
    const selected = pack?.selected;
    const totals = pack?.totals;
    return [
      {
        label: 'Projects updated',
        value: selected?.projects ?? 0,
        hint: 'Distinct projects that received a progression report in this month.',
      },
      {
        label: 'Reports filed',
        value: selected?.reports ?? 0,
        hint: 'Total progression reports dated in this month.\nA project can have one report per date.',
      },
      {
        label: 'Register coverage',
        value: `${selected?.coverage ?? 0}%`,
        hint: 'Share of all projects in Project metadata that have a report this month.',
      },
      {
        label: 'In progress, no report',
        value: selected?.in_progress_missing ?? 0,
        hint: `${selected?.in_progress_updated ?? 0} of ${selected?.in_progress ?? 0} in-progress projects were updated this month.`,
        tone: 'hold',
      },
      {
        label: 'Never updated',
        value: totals?.never_updated ?? 0,
        hint: 'Projects in Project metadata that still have no progression report at all.',
        tone: 'wait',
      },
    ];
  });

  ngOnInit(): void {
    this.load();
  }

  protected selectMonth(item: ProgressMonth): void {
    if (this.month() === item.key) {
      return;
    }
    this.month.set(item.key);
    this.load(item.key);
  }

  protected barHeight(item: ProgressMonth): string {
    return `${Math.max(4, (item.projects / this.monthMax()) * 100)}%`;
  }

  protected districtWidth(count: number): string {
    return `${Math.max(4, (count / this.districtMax()) * 100)}%`;
  }

  protected statusWidth(count: number): string {
    return `${Math.max(4, (count / this.statusMax()) * 100)}%`;
  }

  protected formatDate(value: string): string {
    return displayReportDate(value);
  }

  protected openProject(projectId: number): void {
    void this.router.navigate(['/reports/register'], { queryParams: { id: projectId } });
  }

  private load(month = this.month()): void {
    this.loading.set(true);
    this.error.set('');
    this.api.progressOverview(month).subscribe({
      next: (res) => {
        this.data.set(res);
        this.month.set(res.month.key);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load progress reports. Is the API running?');
      },
    });
  }
}
