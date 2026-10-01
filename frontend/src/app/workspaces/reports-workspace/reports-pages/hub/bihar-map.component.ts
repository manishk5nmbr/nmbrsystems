import { Component, computed, input, output, signal } from '@angular/core';
import { DistrictSummaryRow } from '../../reports-services/reports-api.service';
import biharMap from './bihar-districts.json';

type MapMetric =
  | 'projects'
  | 'completed'
  | 'in_progress'
  | 'tender'
  | 'not_started'
  | 'held'
  | 'land_issue'
  | 'unknowns';

interface DistrictShape {
  name: string;
  cx: number;
  cy: number;
  fs: number;
  d: string;
}

const SHAPES = biharMap.districts as DistrictShape[];

const DISTRICT_ALIASES: Record<string, string> = {
  gaya: 'gayaji',
  purnia: 'purnea',
};

function districtKey(name: string): string {
  const key = (name || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
  return DISTRICT_ALIASES[key] || key;
}

@Component({
  selector: 'app-bihar-map',
  templateUrl: './bihar-map.component.html',
  styleUrl: './bihar-map.component.scss',
})
export class BiharMapComponent {
  readonly districts = input<DistrictSummaryRow[]>([]);
  readonly selected = output<string>();

  protected readonly metric = signal<MapMetric>('projects');
  protected readonly hover = signal('');
  protected readonly width = biharMap.width;
  protected readonly height = biharMap.height;
  protected readonly mapSrc = 'assets/maps/biharmap.png';

  protected readonly metrics: { id: MapMetric; label: string }[] = [
    { id: 'projects', label: 'All projects' },
    { id: 'completed', label: 'Completed' },
    { id: 'in_progress', label: 'In progress' },
    { id: 'tender', label: 'Tender / LoA' },
    { id: 'not_started', label: 'Not started' },
    { id: 'held', label: 'Held / dropped' },
    { id: 'land_issue', label: 'Land issue' },
    { id: 'unknowns', label: 'Unknowns' },
  ];

  protected readonly regions = computed(() => {
    const metric = this.metric();
    const rows = new Map<string, DistrictSummaryRow>();
    for (const row of this.districts()) {
      const key = districtKey(row.name);
      const current = rows.get(key);
      if (!current || (row.projects ?? 0) >= (current.projects ?? 0)) {
        rows.set(key, row);
      }
    }
    const max = Math.max(1, ...this.districts().map((row) => this.value(row, metric)));
    return SHAPES.map((shape) => {
      const row = rows.get(districtKey(shape.name));
      const count = row ? this.value(row, metric) : 0;
      const t = count / max;
      return {
        ...shape,
        name: row?.name ?? shape.name,
        projects: row?.projects ?? 0,
        completed: row?.completed ?? 0,
        in_progress: row?.in_progress ?? 0,
        tender: row?.tender ?? 0,
        not_started: row?.not_started ?? 0,
        held: row?.held ?? 0,
        land_issue: row?.land_issue ?? 0,
        unknowns: row ? this.unknownsOf(row) : 0,
        region: row?.region ?? '',
        division: row?.division ?? '',
        count,
        fill: this.color(metric, t),
      };
    });
  });

  protected readonly active = computed(() => {
    const name = this.hover();
    return this.regions().find((item) => item.name === name) ?? null;
  });

  protected setMetric(id: MapMetric): void {
    this.metric.set(id);
  }

  protected onEnter(name: string): void {
    this.hover.set(name);
  }

  protected onLeave(name: string): void {
    if (this.hover() === name) {
      this.hover.set('');
    }
  }

  protected onSelect(name: string): void {
    this.selected.emit(name);
  }

  private value(row: DistrictSummaryRow, metric: MapMetric): number {
    if (metric === 'completed') {
      return row.completed;
    }
    if (metric === 'in_progress') {
      return row.in_progress;
    }
    if (metric === 'tender') {
      return row.tender;
    }
    if (metric === 'not_started') {
      return row.not_started;
    }
    if (metric === 'held') {
      return row.held;
    }
    if (metric === 'land_issue') {
      return row.land_issue ?? 0;
    }
    if (metric === 'unknowns') {
      return this.unknownsOf(row);
    }
    return row.projects;
  }

  private unknownsOf(row: DistrictSummaryRow): number {
    const classified =
      (row.completed ?? 0) +
      (row.in_progress ?? 0) +
      (row.tender ?? 0) +
      (row.not_started ?? 0) +
      (row.held ?? 0) +
      (row.land_issue ?? 0);
    const remainder = Math.max(0, (row.projects ?? 0) - classified);
    return Math.max(row.unknowns ?? 0, remainder);
  }

  private color(metric: MapMetric, t: number): string {
    const start =
      metric === 'completed'
        ? { r: 232, g: 250, b: 235 }
        : metric === 'unknowns'
          ? { r: 241, g: 245, b: 249 }
          : { r: 255, g: 232, b: 214 };
    const end =
      metric === 'completed'
        ? { r: 22, g: 163, b: 74 }
        : metric === 'unknowns'
          ? { r: 100, g: 116, b: 139 }
          : { r: 242, g: 158, b: 36 };
    const mix = (a: number, b: number) => Math.round(a + (b - a) * t);
    return `rgb(${mix(start.r, end.r)} ${mix(start.g, end.g)} ${mix(start.b, end.b)})`;
  }
}
