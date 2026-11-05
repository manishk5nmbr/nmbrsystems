import { Component, computed, effect, inject, OnDestroy, signal, untracked } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  ReportsApiService,
  SchemeDashboard,
  SchemeStatusKey,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

const DONUT_R = 70;
const DONUT_C = 2 * Math.PI * DONUT_R;
const GAUGE_R = 48;
const GAUGE_C = 2 * Math.PI * GAUGE_R;

/** Trend chart box (SVG units). */
const TREND = { left: 48, right: 624, top: 16, bottom: 226 };
/** Distribution chart box (SVG units). */
const HIST = { left: 48, right: 512, top: 24, bottom: 204, bar: 52 };

const DASHBOARD_ROUTE = '/reports/scheme-dashboard';
const PROJECTS_ROUTE = '/reports/register';

const fmt = (n: number) => n.toLocaleString('en-IN');

/** Top of a y axis with 4 whole-number steps that reaches `max`. */
function niceTop(max: number): number {
  const raw = Math.max(1, max / 4);
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  return Math.max(4, Math.ceil(step) * 4);
}

function monthLabel(iso: string): string {
  const [year, month] = iso.split('-').map(Number);
  return new Date(year, month - 1, 1).toLocaleString('en-IN', { month: 'short', year: 'numeric' });
}

@Component({
  selector: 'app-scheme-dashboard',
  imports: [RouterLink, Spinner],
  templateUrl: './scheme-dashboard.component.html',
  styleUrl: './scheme-dashboard.component.scss',
})
export class SchemeDashboardComponent implements OnDestroy {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly scope = inject(DistrictScopeService);
  private request?: Subscription;
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => this.load());
  });

  protected readonly data = signal<SchemeDashboard | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly schemeId = signal<number | null>(this.urlId('scheme'));
  protected readonly districtId = signal<number | null>(this.urlId('district'));

  protected readonly fmt = fmt;
  /** No scheme selected means every project in the register. */
  protected readonly schemeLabel = computed(() => this.data()?.scheme?.label ?? 'All schemes');
  protected readonly total = computed(() => this.data()?.total ?? 0);

  protected readonly cards = computed(() => {
    const total = this.total();
    return (this.data()?.status ?? []).map((row) => ({
      ...row,
      pct: total ? ((row.count * 100) / total).toFixed(1) + '%' : '0.0%',
      ...this.drill(row.count, { status_key: row.key }),
    }));
  });

  protected readonly donut = computed(() => {
    const total = this.total();
    let offset = 0;
    return this.cards()
      .filter((row) => row.count > 0)
      .map((row) => {
        const length = total ? (row.count / total) * DONUT_C : 0;
        const segment = {
          key: row.key,
          dash: `${length} ${DONUT_C - length}`,
          offset: -offset,
        };
        offset += length;
        return segment;
      });
  });

  protected readonly progress = computed(() => this.data()?.progress ?? null);

  protected readonly gauges = computed(() => {
    const progress = this.progress();
    const total = this.total();
    const gauge = (
      label: string,
      value: number | null,
      reported: number,
      tone: string,
      filter: string,
    ) => ({
      label,
      value,
      tone,
      dash: `${((value ?? 0) / 100) * GAUGE_C} ${GAUGE_C}`,
      basis: `${fmt(reported)} of ${fmt(total)} projects reported`,
      ...this.drill(reported, { reported: filter }),
    });
    return [
      gauge('Physical progress', progress?.physical_avg ?? null, progress?.physical_reported ?? 0, 'in_progress', 'physical'),
      gauge('Financial progress', progress?.financial_avg ?? null, progress?.financial_reported ?? 0, 'completed', 'financial'),
    ];
  });

  protected readonly histogram = computed(() => {
    const rows = this.progress()?.distribution ?? [];
    const top = niceTop(Math.max(0, ...rows.map((row) => row.count)));
    const y = (v: number) => HIST.bottom - (v / top) * (HIST.bottom - HIST.top);
    const slot = (HIST.right - HIST.left) / Math.max(1, rows.length);
    return {
      ticks: [0, 1, 2, 3, 4].map((k) => ({ y: y((top * k) / 4), label: fmt((top * k) / 4) })),
      bars: rows.map((row, i) => {
        const x = HIST.left + i * slot + (slot - HIST.bar) / 2;
        return {
          ...row,
          x,
          y: y(row.count),
          height: HIST.bottom - y(row.count),
          mid: x + HIST.bar / 2,
          full: row.key === 'p100',
          slotX: HIST.left + i * slot,
          slotWidth: slot,
          ...this.drill(row.count, { physical_band: row.key }),
        };
      }),
    };
  });

  protected readonly notReported = computed(() => {
    const progress = this.progress();
    return progress ? Math.max(0, this.total() - progress.physical_reported) : 0;
  });

  protected readonly notReportedDrill = computed(() =>
    this.drill(this.notReported(), { reported: 'no_physical' }),
  );

  protected readonly trend = computed(() => {
    const points = this.data()?.trend ?? [];
    const keys = (this.data()?.status ?? []).map((row) => row.key);
    const max = Math.max(0, ...points.flatMap((p) => keys.map((key) => p.counts[key] ?? 0)));
    const top = niceTop(max);
    const width = TREND.right - TREND.left;
    const x = (i: number) =>
      points.length > 1 ? TREND.left + (i * width) / (points.length - 1) : TREND.left + width / 2;
    const y = (v: number) => TREND.bottom - (v / top) * (TREND.bottom - TREND.top);
    return {
      ticks: [0, 1, 2, 3, 4].map((k) => ({ y: y((top * k) / 4), label: fmt((top * k) / 4) })),
      months: points.map((p, i) => ({ x: x(i), label: monthLabel(p.month) })),
      series: keys.map((key) => ({
        key,
        points: points.map((p, i) => `${x(i)},${y(p.counts[key] ?? 0)}`).join(' '),
        last: points.length
          ? { x: x(points.length - 1), y: y(points[points.length - 1].counts[key] ?? 0) }
          : null,
      })),
      single: points.length < 2,
    };
  });

  protected readonly insights = computed(() => {
    const cards = this.cards();
    const total = this.total();
    const scheme = this.schemeLabel();
    if (!total) {
      return [];
    }
    const find = (key: SchemeStatusKey) => cards.find((row) => row.key === key);
    const completed = find('completed');
    const land = find('land_issue');
    const largest = [...cards].sort((a, b) => b.count - a.count)[0];
    const progress = this.progress();
    const items: { key: string; text: string }[] = [];
    if (completed) {
      items.push({
        key: 'completed',
        text: `${completed.pct} of ${scheme} projects are completed (${fmt(completed.count)} of ${fmt(total)}).`,
      });
    }
    if (largest && largest.key !== 'completed') {
      items.push({
        key: largest.key,
        text: `${largest.label} is the largest group: ${fmt(largest.count)} projects (${largest.pct}).`,
      });
    }
    if (land?.count) {
      items.push({ key: 'land_issue', text: `${fmt(land.count)} projects (${land.pct}) are facing land issues.` });
    }
    if (progress && (progress.physical_avg != null || progress.financial_avg != null)) {
      const part = (value: number | null) => (value == null ? 'not reported' : `${value}%`);
      items.push({
        key: 'in_progress',
        text: `Average physical progress is ${part(progress.physical_avg)} and financial progress is ${part(progress.financial_avg)}.`,
      });
    }
    return items;
  });

  protected readonly donutR = DONUT_R;
  protected readonly gaugeR = GAUGE_R;
  protected readonly trendBox = TREND;
  protected readonly histBox = HIST;

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  protected onScheme(value: string): void {
    this.schemeId.set(Number(value) || null);
    this.load();
  }

  protected onDistrict(value: string): void {
    this.districtId.set(Number(value) || null);
    this.load();
  }

  protected clearFilters(): void {
    if (this.districtId() == null && this.schemeId() == null) {
      return;
    }
    this.districtId.set(null);
    this.schemeId.set(null);
    this.load();
  }

  protected openProjects(query: Record<string, string | number>): void {
    void this.router.navigate([PROJECTS_ROUTE], { queryParams: query });
  }

  private urlId(name: string): number | null {
    return Number(this.route.snapshot.queryParamMap.get(name)) || null;
  }

  /** Link to the Projects register for one dashboard number; no link when there is nothing to open. */
  private drill(count: number, filter: Record<string, string>) {
    const data = this.data();
    const schemeId = data?.scheme?.id;
    const district = data?.districts.find((row) => row.id === data.district);
    const query: Record<string, string | number> = { ...filter };
    const back: Record<string, number> = {};
    if (schemeId) {
      query['scheme_id'] = schemeId;
      back['scheme'] = schemeId;
    }
    if (district) {
      query['district'] = district.name;
      back['district'] = district.id;
    }
    query['dashboardUrl'] = this.router.serializeUrl(
      this.router.createUrlTree([DASHBOARD_ROUTE], { queryParams: back }),
    );
    return { link: count > 0 && this.auth.hasModule('projects') ? PROJECTS_ROUTE : null, query };
  }

  /** Keeps the filters in the URL, so Back from the register returns to the same view. */
  private syncUrl(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { scheme: this.schemeId(), district: this.districtId() },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  private load(): void {
    this.loading.set(true);
    this.error.set('');
    // Cancel the previous request so a slow, older response cannot overwrite newer filters.
    this.request?.unsubscribe();
    this.request = this.api.schemeDashboard({ scheme: this.schemeId(), district: this.districtId() }).subscribe({
      next: (res) => {
        this.schemeId.set(res.scheme?.id ?? null);
        if (res.district != null && !res.districts.some((d) => d.id === res.district)) {
          // The header district scope changed and no longer covers this district.
          this.districtId.set(null);
          this.load();
          return;
        }
        this.data.set(res);
        this.loading.set(false);
        this.syncUrl();
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load the scheme dashboard. Is the API running?');
      },
    });
  }
}
