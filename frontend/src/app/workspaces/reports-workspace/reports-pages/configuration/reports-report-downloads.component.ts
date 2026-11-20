import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  DownloadScope,
  ReportDownloadKind,
  ReportDownloadPeriod,
  ReportDownloadReportRow,
  ReportDownloadStats,
  ReportDownloadUserRow,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { displayReportDate, displayReportDateTime } from '../../reports-services/reports-date';

type KindTab = 'all' | ReportDownloadKind;
type SortKey = 'name' | 'downloads' | 'users' | 'last';
type PeriodView = 'week' | 'month' | 'quarter';

const PERIOD_OPTIONS: { key: PeriodView; label: string; noun: string }[] = [
  { key: 'week', label: 'Weeks', noun: 'week' },
  { key: 'month', label: 'Months', noun: 'month' },
  { key: 'quarter', label: 'Quarters', noun: 'quarter' },
];
type UserSortKey = 'name' | 'downloads' | 'excel' | 'ppt' | 'reports' | 'last';

const PAGE_SIZE = 25;
const DEFAULT_DAYS = 90;
const CHART = { width: 560, height: 230, left: 38, right: 12, top: 14, bottom: 28 };

interface ChartPoint {
  x: number;
  y: number;
}

function isoDate(value: Date): string {
  const month = String(value.getMonth() + 1).padStart(2, '0');
  const day = String(value.getDate()).padStart(2, '0');
  return `${value.getFullYear()}-${month}-${day}`;
}

/** Round a maximum up to 1, 2, 5 x 10^n so the axis ticks are tidy. */
function niceMax(value: number): number {
  if (value <= 5) {
    return 5;
  }
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 5, 10]) {
    if (value <= step * power) {
      return step * power;
    }
  }
  return 10 * power;
}

@Component({
  selector: 'app-reports-report-downloads',
  imports: [FormsModule, PageHeader, Btn, Spinner],
  templateUrl: './reports-report-downloads.component.html',
  styleUrl: './reports-report-downloads.component.scss',
})
export class ReportsReportDownloadsComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly stats = signal<ReportDownloadStats | null>(null);
  protected readonly loading = signal(false);
  protected readonly exporting = signal(false);
  protected readonly error = signal('');
  protected readonly kindTab = signal<KindTab>('all');
  protected readonly search = signal('');
  protected readonly sortKey = signal<SortKey>('downloads');
  protected readonly sortDir = signal<'asc' | 'desc'>('desc');
  protected readonly includeNever = signal(false);
  protected readonly selectedKey = signal('');
  protected readonly selectedUserId = signal<number | null>(null);
  protected readonly userSortKey = signal<UserSortKey>('downloads');
  protected readonly userSortDir = signal<'asc' | 'desc'>('desc');
  protected readonly page = signal(1);

  protected from = '';
  protected to = '';
  /** Global (default), Personal, or All (both). */
  protected scope: DownloadScope = 'global';

  protected readonly cards = computed(() => this.stats()?.cards ?? null);

  protected readonly rows = computed<ReportDownloadReportRow[]>(() => {
    const query = this.search().trim().toLowerCase();
    const tab = this.kindTab();
    const key = this.sortKey();
    const sign = this.sortDir() === 'asc' ? 1 : -1;
    const items = (this.stats()?.reports ?? []).filter(
      (row) =>
        (this.includeNever() || row.downloads > 0) &&
        (tab === 'all' || row.kind === tab) &&
        (!query || row.name.toLowerCase().includes(query)),
    );
    return [...items].sort((a, b) => {
      const left = key === 'name' ? a.name.toLowerCase() : key === 'last' ? a.last || '' : a[key];
      const right = key === 'name' ? b.name.toLowerCase() : key === 'last' ? b.last || '' : b[key];
      return left < right ? -sign : left > right ? sign : 0;
    });
  });

  protected readonly userRows = computed<ReportDownloadUserRow[]>(() => {
    const key = this.userSortKey();
    const sign = this.userSortDir() === 'asc' ? 1 : -1;
    return [...(this.stats()?.users ?? [])].sort((a, b) => {
      const left = key === 'name' ? a.name.toLowerCase() : key === 'last' ? a.last || '' : a[key];
      const right = key === 'name' ? b.name.toLowerCase() : key === 'last' ? b.last || '' : b[key];
      return left < right ? -sign : left > right ? sign : 0;
    });
  });

  protected readonly maxUserDownloads = computed(() =>
    Math.max(1, ...(this.stats()?.users ?? []).map((row) => row.downloads)),
  );

  protected readonly selectedUserName = computed(
    () => this.stats()?.users.find((row) => row.user_id === this.selectedUserId())?.name || '',
  );

  protected readonly maxDownloads = computed(() =>
    Math.max(1, ...(this.stats()?.reports ?? []).map((row) => row.downloads)),
  );

  protected readonly neverCount = computed(
    () => (this.stats()?.reports ?? []).filter((row) => row.downloads === 0).length,
  );

  protected readonly excelShare = computed(() => this.share(this.cards()?.excel));
  protected readonly pptShare = computed(() => this.share(this.cards()?.ppt));

  protected readonly selectedName = computed(
    () => this.stats()?.reports.find((row) => row.key === this.selectedKey())?.name || '',
  );

  protected readonly pageCount = computed(() =>
    Math.max(1, Math.ceil((this.stats()?.recent.count ?? 0) / PAGE_SIZE)),
  );

  // --- chart --------------------------------------------------------------
  protected readonly chart = CHART;
  protected readonly periodOptions = PERIOD_OPTIONS;
  protected readonly periodView = signal<PeriodView>('week');

  /** The points the single chart draws: weeks, months or financial-year quarters. */
  protected readonly periodSeries = computed<ReportDownloadPeriod[]>(() => {
    const stats = this.stats();
    if (!stats) {
      return [];
    }
    switch (this.periodView()) {
      case 'month':
        return stats.monthly ?? [];
      case 'quarter':
        return stats.quarterly ?? [];
      default:
        return stats.weekly ?? [];
    }
  });

  protected readonly periodNoun = computed(
    () => PERIOD_OPTIONS.find((option) => option.key === this.periodView())?.noun ?? 'week',
  );

  protected readonly yMax = computed(() => {
    const periods = this.periodSeries();
    return niceMax(Math.max(0, ...periods.map((period) => Math.max(period.excel, period.ppt))));
  });

  protected readonly yTicks = computed(() => {
    const max = this.yMax();
    return [0, 1, 2, 3, 4].map((index) => {
      const value = (max * index) / 4;
      return { value: Math.round(value), y: this.yFor(value) };
    });
  });

  protected readonly xLabels = computed(() => {
    const periods = this.periodSeries();
    const every = Math.max(1, Math.ceil(periods.length / 8));
    return periods
      .map((period, index) => ({
        label: period.label,
        x: this.xFor(index, periods.length),
        index,
      }))
      .filter((item) => item.index % every === 0);
  });

  protected readonly excelPoints = computed(() => this.points('excel'));
  protected readonly pptPoints = computed(() => this.points('ppt'));
  protected readonly excelLine = computed(() => this.toPath(this.excelPoints()));
  protected readonly pptLine = computed(() => this.toPath(this.pptPoints()));

  ngOnInit(): void {
    const today = new Date();
    const start = new Date(today);
    start.setDate(start.getDate() - DEFAULT_DAYS);
    this.from = isoDate(start);
    this.to = isoDate(today);
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api
      .reportDownloadStats({
        from: this.from || undefined,
        to: this.to || undefined,
        scope: this.scope,
        report_key: this.selectedKey() || undefined,
        user_id: this.selectedUserId() ?? undefined,
        limit: PAGE_SIZE,
        offset: (this.page() - 1) * PAGE_SIZE,
      })
      .subscribe({
        next: (res) => {
          this.stats.set(res);
          this.loading.set(false);
        },
        error: (err) => {
          this.loading.set(false);
          this.error.set(
            err?.status === 403
              ? 'Only a Super User can view report download statistics.'
              : 'Could not load report download statistics.',
          );
        },
      });
  }

  protected applyRange(): void {
    this.page.set(1);
    this.load();
  }

  /** The chosen report or user may not exist in the other scope, so start clean. */
  protected changeScope(scope: DownloadScope): void {
    this.scope = scope;
    this.selectedKey.set('');
    this.selectedUserId.set(null);
    this.page.set(1);
    this.load();
  }

  protected setPeriod(view: PeriodView): void {
    this.periodView.set(view);
  }

  protected setKind(tab: KindTab): void {
    this.kindTab.set(tab);
  }

  protected sortBy(key: SortKey): void {
    if (this.sortKey() === key) {
      this.sortDir.update((dir) => (dir === 'asc' ? 'desc' : 'asc'));
      return;
    }
    this.sortKey.set(key);
    this.sortDir.set(key === 'name' ? 'asc' : 'desc');
  }

  protected sortMark(key: SortKey): string {
    return this.sortKey() === key ? (this.sortDir() === 'asc' ? '▲' : '▼') : '';
  }

  protected pickReport(row: ReportDownloadReportRow): void {
    this.selectedKey.set(this.selectedKey() === row.key ? '' : row.key);
    this.page.set(1);
    this.load();
  }

  protected clearReport(): void {
    this.selectedKey.set('');
    this.page.set(1);
    this.load();
  }

  protected sortUsersBy(key: UserSortKey): void {
    if (this.userSortKey() === key) {
      this.userSortDir.update((dir) => (dir === 'asc' ? 'desc' : 'asc'));
      return;
    }
    this.userSortKey.set(key);
    this.userSortDir.set(key === 'name' ? 'asc' : 'desc');
  }

  protected userSortMark(key: UserSortKey): string {
    return this.userSortKey() === key ? (this.userSortDir() === 'asc' ? '▲' : '▼') : '';
  }

  protected pickUser(row: ReportDownloadUserRow): void {
    if (row.user_id === null) {
      return;
    }
    this.selectedUserId.set(this.selectedUserId() === row.user_id ? null : row.user_id);
    this.page.set(1);
    this.load();
  }

  protected clearUser(): void {
    this.selectedUserId.set(null);
    this.page.set(1);
    this.load();
  }

  protected userBarWidth(row: ReportDownloadUserRow): number {
    return (row.downloads / this.maxUserDownloads()) * 100;
  }

  protected goTo(page: number): void {
    this.page.set(Math.min(Math.max(1, page), this.pageCount()));
    this.load();
  }

  protected exportStats(): void {
    if (this.exporting()) {
      return;
    }
    this.exporting.set(true);
    this.api
      .exportReportDownloadStats({
        from: this.from || undefined,
        to: this.to || undefined,
        scope: this.scope,
      })
      .subscribe({
        next: (blob) => {
          this.api.saveBlob(blob, `Report-Download-Statistics-${this.from}-to-${this.to}.xlsx`);
          this.exporting.set(false);
        },
        error: () => {
          this.exporting.set(false);
          this.error.set('Could not export the statistics.');
        },
      });
  }

  protected barWidth(row: ReportDownloadReportRow): number {
    return (row.downloads / this.maxDownloads()) * 100;
  }

  protected kindLabel(kind: ReportDownloadKind): string {
    return kind === 'ppt' ? 'PPT' : 'Excel';
  }

  protected formatDay(value: string | null): string {
    // The API sends a full timestamp; keep only the date part.
    return displayReportDate(value ? value.slice(0, 10) : value);
  }

  protected formatWhen(value: string | null): string {
    return displayReportDateTime(value);
  }

  protected formatRange(): string {
    return `${displayReportDate(this.from)} – ${displayReportDate(this.to)}`;
  }

  private share(count: number | undefined): number {
    const total = this.cards()?.total ?? 0;
    return total && count ? Math.round((count * 100) / total) : 0;
  }

  private xFor(index: number, length: number): number {
    const span = CHART.width - CHART.left - CHART.right;
    return CHART.left + (length <= 1 ? span / 2 : (index * span) / (length - 1));
  }

  private yFor(value: number): number {
    const span = CHART.height - CHART.top - CHART.bottom;
    return CHART.top + span - (value / this.yMax()) * span;
  }

  private points(kind: 'excel' | 'ppt'): ChartPoint[] {
    const periods = this.periodSeries();
    return periods.map((period, index) => ({
      x: this.xFor(index, periods.length),
      y: this.yFor(period[kind]),
    }));
  }

  private toPath(points: ChartPoint[]): string {
    return points.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
  }
}
