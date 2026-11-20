import { Component, computed, effect, inject, OnDestroy, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  ExtensionAnalytics,
  ExtensionCount,
  ExtensionProject,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

type ProjectTab = 'all' | 'repeat' | 'past_due';

const fmt = (n: number) => n.toLocaleString('en-IN');

/** DD/MM/YYYY from an ISO date, as the rest of the app shows dates. */
function ddmmyyyy(iso: string | null): string {
  if (!iso) {
    return '–';
  }
  const [year, month, day] = iso.split('-');
  return `${day}/${month}/${year}`;
}

// TODO(extension-analytics): Under development. This page is hidden: its menu item and
// route are commented out (navigation.config.ts, reports.routes.ts). Enable both after
// the planned enhancements are done.
@Component({
  selector: 'app-extension-analytics',
  imports: [RouterLink, Spinner],
  templateUrl: './extension-analytics.component.html',
  styleUrl: './extension-analytics.component.scss',
})
export class ExtensionAnalyticsComponent implements OnDestroy {
  private readonly api = inject(ReportsApiService);
  private readonly scope = inject(DistrictScopeService);
  private request?: Subscription;
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => this.load());
  });

  protected readonly data = signal<ExtensionAnalytics | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly districtId = signal<number | null>(null);
  protected readonly tab = signal<ProjectTab>('all');

  protected readonly fmt = fmt;
  protected readonly date = ddmmyyyy;

  protected readonly cards = computed(() => {
    const cards = this.data()?.cards;
    return [
      { label: 'Projects with extensions', value: cards?.projects_extended ?? 0, tone: 'blue' },
      { label: 'Extensions granted', value: cards?.extensions ?? 0, tone: 'blue' },
      { label: 'Total days added', value: cards?.total_days ?? 0, tone: 'amber' },
      { label: 'Average days per project', value: cards?.average_days ?? 0, tone: 'amber' },
      { label: 'Repeat extensions', value: cards?.repeat_projects ?? 0, tone: 'purple' },
      { label: 'Past extended date', value: cards?.past_due_projects ?? 0, tone: 'red' },
    ];
  });

  protected readonly lengths = computed(() => this.bars(this.data()?.lengths ?? []));
  protected readonly reasons = computed(() => this.bars(this.data()?.reasons ?? []));
  protected readonly repeats = computed(() => this.bars(this.data()?.repeat ?? []));

  protected readonly timeline = computed(() => {
    const rows = this.data()?.timeline ?? [];
    const max = Math.max(1, ...rows.map((r) => (r.original_days ?? 0) + r.extension_days));
    return rows.map((row) => ({
      ...row,
      originalWidth: ((row.original_days ?? 0) / max) * 100,
      extensionWidth: (row.extension_days / max) * 100,
    }));
  });

  protected readonly projects = computed<ExtensionProject[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    switch (this.tab()) {
      case 'repeat':
        return data.repeat_projects;
      case 'past_due':
        return data.past_due;
      default:
        return data.projects;
    }
  });

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  protected onDistrict(value: string): void {
    this.districtId.set(Number(value) || null);
    this.load();
  }

  protected setTab(tab: ProjectTab): void {
    this.tab.set(tab);
  }

  private bars(rows: ExtensionCount[]) {
    const max = Math.max(1, ...rows.map((row) => row.count));
    return rows.map((row) => ({ ...row, width: (row.count / max) * 100 }));
  }

  private load(): void {
    this.loading.set(true);
    this.error.set('');
    // Cancel the previous request so a slow, older response cannot overwrite newer filters.
    this.request?.unsubscribe();
    this.request = this.api.extensionAnalytics({ district: this.districtId() }).subscribe({
      next: (res) => {
        if (res.district != null && !res.districts.some((d) => d.id === res.district)) {
          this.districtId.set(null);
        }
        this.data.set(res);
        this.loading.set(false);
      },
      error: () => {
        this.error.set('Could not load extension analytics.');
        this.loading.set(false);
      },
    });
  }
}
