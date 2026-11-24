import { Component, computed, effect, inject, OnDestroy, signal, untracked } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  AmountBasisKey,
  AmountBracket,
  AmountBracketDashboard,
  AmountCell,
  ReportsApiService,
  SchemeStatusKey,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

type Measure = 'count' | 'value';

const DASHBOARD_ROUTE = '/reports/amount-brackets';
const PROJECTS_ROUTE = '/reports/register';
/** Schemes shown in the table before "Show all". */
const MATRIX_ROWS = 5;
const DONUT_R = 70;
const DONUT_C = 2 * Math.PI * DONUT_R;
/** Donut shades, smallest bracket lightest; the colour carries size, not status. */
const DONUT_SHADES = ['#dbe7f6', '#bcd3ee', '#93b7e3', '#6b9bd6', '#4a7fc4', '#2f63a8', '#1d4a85', '#12335e'];

const fmt = (n: number) => n.toLocaleString('en-IN');
const fmtCr = (n: number) =>
  '₹ ' + n.toLocaleString('en-IN', { maximumFractionDigits: n >= 100 ? 0 : n >= 1 ? 1 : 2 }) + ' Cr';

interface Drill {
  link: string | null;
  query: Record<string, string | number>;
}

@Component({
  selector: 'app-amount-brackets',
  imports: [RouterLink, Spinner],
  templateUrl: './amount-brackets.component.html',
  styleUrl: './amount-brackets.component.scss',
})
export class AmountBracketsComponent implements OnDestroy {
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

  protected readonly data = signal<AmountBracketDashboard | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');

  private readonly params = this.route.snapshot.queryParamMap;
  protected readonly basis = signal<AmountBasisKey>(
    this.params.get('basis') === 'agreement' ? 'agreement' : 'aa',
  );
  protected readonly measure = signal<Measure>(this.params.get('measure') === 'value' ? 'value' : 'count');
  protected readonly schemeId = signal<number | null>(Number(this.params.get('scheme')) || null);
  protected readonly districtId = signal<number | null>(Number(this.params.get('district')) || null);
  protected readonly includeDropped = signal(this.params.get('dropped') === '1');
  /** Statuses switched off in the legend (Dropped is switched by includeDropped instead). */
  protected readonly hidden = signal<ReadonlySet<SchemeStatusKey>>(new Set());
  protected readonly showAllSchemes = signal(false);

  protected readonly fmt = fmt;
  protected readonly fmtCr = fmtCr;
  protected readonly donutR = DONUT_R;

  protected readonly basisLabel = computed(
    () => this.data()?.bases.find((b) => b.key === this.basis())?.label ?? 'A.A. amount',
  );
  protected readonly schemeLabel = computed(() => this.data()?.scheme?.label ?? 'All schemes');

  /** Legend entries; Dropped is off unless included. */
  protected readonly legend = computed(() =>
    (this.data()?.statuses ?? []).map((s) => ({
      ...s,
      on: s.key === 'dropped' ? this.includeDropped() : !this.hidden().has(s.key),
    })),
  );

  private readonly visibleKeys = computed(() =>
    this.legend()
      .filter((s) => s.on)
      .map((s) => s.key),
  );

  private amount(cell: AmountCell): number {
    return this.measure() === 'value' ? cell.value_cr : cell.count;
  }

  /** One bar per bracket, totals over the statuses switched on. */
  protected readonly bars = computed(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const keys = this.visibleKeys();
    const valueMode = this.measure() === 'value';
    const rows = data.brackets.map((bracket) => {
      const cells = keys.map((key) => ({ key, ...bracket.status[key] }));
      const count = cells.reduce((sum, c) => sum + c.count, 0);
      const value = cells.reduce((sum, c) => sum + c.value_cr, 0);
      return { bracket, cells, count, value };
    });
    // The "Amount not entered" bar has no value, so it does not set the scale in value mode.
    const max = Math.max(
      1e-9,
      ...rows.filter((r) => !(valueMode && r.bracket.missing)).map((r) => (valueMode ? r.value : r.count)),
    );
    const statusLabel = new Map(data.statuses.map((s) => [s.key, s.label]));
    return rows.map(({ bracket, cells, count, value }) => {
      const barAmount = valueMode ? value : count;
      return {
      key: bracket.key,
      label: bracket.label,
      missing: bracket.missing,
      count,
      value,
      /** Bar length as a share (0..1) of the longest bar. */
      fill: Math.min(1, barAmount / max),
      // The register filters one status at a time, so the whole bar opens only when every
      // status is shown; otherwise its rows would not match the number on the bar.
      drill: this.drill(this.hidden().size ? 0 : count, this.band(bracket)),
      segments: cells
        .filter((c) => c.count > 0)
        .map((c) => {
          const amount = this.amount(c);
          return {
            key: c.key,
            /** Share of this bar, in %. */
            width: barAmount ? (amount / barAmount) * 100 : 0,
            tip: `${bracket.label}${bracket.missing ? '' : ' Cr'} · ${statusLabel.get(c.key)}: ${fmt(c.count)} projects, ${fmtCr(c.value_cr)}`,
            ...this.drill(c.count, { ...this.band(bracket), status_key: c.key }),
          };
        })
        .filter((s) => s.width > 0),
      };
    });
  });

  protected readonly summary = computed(() => this.data()?.summary ?? null);

  /** Share of total value by bracket ("Amount not entered" has no value). */
  protected readonly donut = computed(() => {
    const brackets = (this.data()?.brackets ?? []).filter((b) => !b.missing);
    const total = brackets.reduce((sum, b) => sum + b.value_cr, 0);
    let offset = 0;
    return brackets.map((b, i) => {
      const length = total ? (b.value_cr / total) * DONUT_C : 0;
      const seg = {
        key: b.key,
        label: b.label,
        pct: b.value_pct,
        color: DONUT_SHADES[Math.min(i, DONUT_SHADES.length - 1)],
        dash: `${length} ${DONUT_C - length}`,
        offset: -offset,
      };
      offset += length;
      return seg;
    });
  });

  protected readonly matrixColumns = computed(() =>
    (this.data()?.brackets ?? []).map((b) => ({ key: b.key, label: b.missing ? 'Not entered' : b.label })),
  );

  /** Scheme × bracket table with heat shading per cell. */
  protected readonly matrix = computed(() => {
    const data = this.data();
    if (!data) {
      return { rows: [], hiddenCount: 0 };
    }
    const brackets = data.brackets;
    const max = Math.max(
      1e-9,
      ...data.scheme_matrix.flatMap((row) => brackets.map((b) => this.amount(row.cells[b.key]))),
    );
    const rows = data.scheme_matrix.map((row) => ({
      id: row.id,
      label: row.label,
      total: row.total,
      value: row.value_cr,
      cells: brackets.map((b) => {
        const cell = row.cells[b.key];
        const amount = this.amount(cell);
        const query: Record<string, string> = { ...this.band(b) };
        return {
          key: b.key,
          count: cell.count,
          text: cell.count ? (this.measure() === 'value' ? fmtCr(cell.value_cr) : fmt(cell.count)) : '–',
          heat: amount ? 0.12 + 0.6 * (amount / max) : 0,
          // "No scheme" rows cannot be opened by scheme; open them under All schemes instead.
          ...(row.id ? this.drill(cell.count, query, row.id) : { link: null, query }),
        };
      }),
    }));
    const limit = this.showAllSchemes() ? rows.length : MATRIX_ROWS;
    return { rows: rows.slice(0, limit), hiddenCount: Math.max(0, rows.length - limit) };
  });

  /** Plain-language notes so a first-time reader knows how far to trust the chart. */
  protected readonly notes = computed(() => {
    const data = this.data();
    const s = data?.summary;
    if (!data || !s || !s.total) {
      return [];
    }
    const notes: string[] = [];
    const missing = s.total - s.with_amount;
    if (missing) {
      notes.push(
        `${this.basisLabel()} is entered for ${fmt(s.with_amount)} of ${fmt(s.total)} projects (${s.coverage_pct}%). ` +
          `${fmt(missing)} are in "Amount not entered".`,
      );
    }
    if (!data.include_dropped && data.dropped_count) {
      notes.push(`${fmt(data.dropped_count)} dropped projects are not counted. Switch on Dropped in the legend to include them.`);
    }
    return notes;
  });

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  protected setBasis(basis: AmountBasisKey): void {
    if (basis !== this.basis()) {
      this.basis.set(basis);
      this.load();
    }
  }

  protected setMeasure(measure: Measure): void {
    this.measure.set(measure);
    this.syncUrl();
  }

  protected toggleStatus(key: SchemeStatusKey): void {
    if (key === 'dropped') {
      this.includeDropped.update((on) => !on);
      this.load();
      return;
    }
    this.hidden.update((set) => {
      const next = new Set(set);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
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
    this.schemeId.set(null);
    this.districtId.set(null);
    this.load();
  }

  protected openProjects(drill: Drill): void {
    if (drill.link) {
      void this.router.navigate([drill.link], { queryParams: drill.query });
    }
  }

  /** The register filter for one bracket: same basis, same edges, lower edge included. */
  private band(bracket: AmountBracket): Record<string, string> {
    const basis = this.basis();
    return {
      amount_band: bracket.missing
        ? `${basis}:missing`
        : `${basis}:${bracket.min_cr ?? ''}:${bracket.max_cr ?? ''}`,
    };
  }

  /** Link to the Projects register for one number; no link when there is nothing to open. */
  private drill(count: number, filter: Record<string, string>, schemeOverride?: number): Drill {
    const data = this.data();
    const schemeId = schemeOverride ?? data?.scheme?.id;
    const district = data?.districts.find((row) => row.id === data.district);
    const query: Record<string, string | number> = { ...filter };
    if (!this.includeDropped()) {
      query['exclude_dropped'] = '1';
    }
    if (schemeId) {
      query['scheme_id'] = schemeId;
    }
    if (district) {
      query['district'] = district.name;
    }
    query['dashboardUrl'] = this.router.serializeUrl(
      this.router.createUrlTree([DASHBOARD_ROUTE], { queryParams: this.urlState() }),
    );
    return { link: count > 0 && this.auth.hasModule('projects') ? PROJECTS_ROUTE : null, query };
  }

  private urlState(): Record<string, string | number | null> {
    return {
      basis: this.basis() === 'aa' ? null : this.basis(),
      measure: this.measure() === 'count' ? null : this.measure(),
      scheme: this.schemeId(),
      district: this.districtId(),
      dropped: this.includeDropped() ? '1' : null,
    };
  }

  /** Keeps the view in the URL, so a shared link or Back from the register opens the same view. */
  private syncUrl(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: this.urlState(),
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  private load(): void {
    this.loading.set(true);
    this.error.set('');
    // Cancel the previous request so a slow, older response cannot overwrite newer filters.
    this.request?.unsubscribe();
    this.request = this.api
      .amountBrackets({
        basis: this.basis(),
        scheme: this.schemeId(),
        district: this.districtId(),
        include_dropped: this.includeDropped(),
      })
      .subscribe({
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
          this.error.set('Could not load the amount wise dashboard. Is the API running?');
        },
      });
  }
}
