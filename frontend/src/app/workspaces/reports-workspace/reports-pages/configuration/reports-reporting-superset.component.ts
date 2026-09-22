import { Component, computed, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import {
  SUPERSET_COLUMNS,
  SUPERSET_GRAIN_LABEL,
  SUPERSET_SCREENS,
  SUPERSET_STATUS_LABEL,
  SupersetColumn,
  SupersetGrain,
  SupersetScreen,
} from '../../reports-config/reporting-superset.catalog';

type GrainFilter = 'all' | SupersetGrain;
type StatusFilter = 'all' | 'live' | 'proposed';

@Component({
  selector: 'app-reports-reporting-superset',
  imports: [PageHeader, FormsModule, RouterLink],
  templateUrl: './reports-reporting-superset.component.html',
  styleUrl: './reports-reporting-superset.component.scss',
})
export class ReportsReportingSupersetComponent {
  protected readonly screens = SUPERSET_SCREENS;
  protected readonly grainLabel = SUPERSET_GRAIN_LABEL;
  protected readonly statusLabel = SUPERSET_STATUS_LABEL;
  protected readonly query = signal('');
  protected readonly grain = signal<GrainFilter>('all');
  protected readonly status = signal<StatusFilter>('all');
  protected readonly screenKey = signal('all');

  protected readonly grainFilters: { id: GrainFilter; label: string }[] = [
    { id: 'all', label: 'All grains' },
    { id: 'one_to_one', label: '1:1' },
    { id: 'latest_child', label: 'Latest child' },
    { id: 'own_table', label: 'Own table' },
  ];
  protected readonly statusFilters: { id: StatusFilter; label: string }[] = [
    { id: 'all', label: 'Live + proposed' },
    { id: 'live', label: 'Already live' },
    { id: 'proposed', label: 'Proposed' },
  ];

  protected readonly columns = computed(() => {
    const q = this.query().trim().toLowerCase();
    const grain = this.grain();
    const status = this.status();
    const screen = this.screenKey();
    return SUPERSET_COLUMNS.filter((col) => {
      if (grain !== 'all' && col.grain !== grain) {
        return false;
      }
      if (status !== 'all' && col.status !== status) {
        return false;
      }
      if (screen !== 'all' && !col.screens.includes(screen)) {
        return false;
      }
      if (!q) {
        return true;
      }
      return this.columnText(col).includes(q);
    });
  });

  protected readonly counts = computed(() => ({
    one: SUPERSET_COLUMNS.filter((col) => col.grain === 'one_to_one').length,
    latest: SUPERSET_COLUMNS.filter((col) => col.grain === 'latest_child').length,
    own: SUPERSET_COLUMNS.filter((col) => col.grain === 'own_table').length,
    shown: this.columns().length,
  }));

  protected screenName(key: string): string {
    return SUPERSET_SCREENS.find((row) => row.key === key)?.name ?? key;
  }

  protected readsSuperset(screen: SupersetScreen): boolean {
    return screen.reads === 'superset';
  }

  private columnText(col: SupersetColumn): string {
    return [col.key, col.label, col.source, col.latestRule || '', this.grainLabel[col.grain]]
      .join(' ')
      .toLowerCase();
  }
}
