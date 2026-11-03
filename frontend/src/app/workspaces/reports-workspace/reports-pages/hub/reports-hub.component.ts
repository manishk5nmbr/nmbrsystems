import { Component, computed, effect, HostListener, inject, OnInit, signal, untracked } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  InteractivePreset,
  ReportFundStat,
  ReportStats,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { displayReportDateTime } from '../../reports-services/reports-date';
import { BiharMapComponent } from './bihar-map.component';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

@Component({
  selector: 'app-reports-hub',
  imports: [PageHeader, RouterLink, Spinner, BiharMapComponent, Btn],
  templateUrl: './reports-hub.component.html',
  styleUrl: './reports-hub.component.scss',
})
export class ReportsHubComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly router = inject(Router);
  private readonly scope = inject(DistrictScopeService);
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => this.loadStats());
  });

  protected readonly stats = signal<ReportStats | null>(null);
  protected readonly savedReports = signal<InteractivePreset[]>([]);
  protected readonly presetsLoading = signal(true);
  protected readonly error = signal('');
  protected readonly loading = signal(true);

  protected readonly funds = computed(() => this.stats()?.funds ?? []);
  protected readonly fundMax = computed(() => Math.max(1, ...this.funds().map((item) => item.count)));
  protected readonly districtRows = computed(() => this.stats()?.district_rows ?? []);
  protected readonly openHint = signal('');
  protected readonly registerCards = computed(() => {
    const stats = this.stats();
    return [
      {
        label: 'Projects',
        value: stats?.projects ?? 0,
        hint: 'Every project currently in the Projects register.\nOne row is one hospital or health facility project.',
      },
      {
        label: 'Districts',
        value: stats?.districts ?? 0,
        hint: 'Bihar districts that have at least one project in the register.\nUse the map below to open that district sheet.',
      },
      {
        label: 'Types of funds',
        value: stats?.schemes ?? 0,
        hint: 'Distinct funding sources tagged on those projects.\nNHM, XV-FC, PM-ABHIM, State Fund, and others.',
      },
    ];
  });
  protected readonly statusCards = computed(() => {
    const status = this.stats()?.status;
    return [
      {
        label: 'Completed',
        value: status?.completed ?? 0,
        tone: 'done',
        hint: 'Projects whose Status is Completed.',
      },
      {
        label: 'Dropped',
        value: status?.dropped ?? 0,
        tone: 'hold',
        hint: 'Projects whose Status is Dropped.',
      },
      {
        label: 'In-Progress',
        value: status?.in_progress ?? 0,
        tone: 'live',
        hint: 'Projects whose Status is In-Progress.\nConstruction is underway on site.',
      },
      {
        label: 'In-Tender',
        value: status?.tender ?? 0,
        tone: 'wait',
        hint: 'Projects whose Status is In-Tender.',
      },
      {
        label: 'LoA/Agreement',
        value: status?.loa ?? 0,
        tone: 'wait',
        hint: 'Projects whose Status is LoA/Agreement.',
      },
      {
        label: 'Others',
        value: status?.others ?? 0,
        tone: 'idle',
        hint: 'Projects whose Status is Others, or left blank.',
      },
      {
        label: 'Work Not Started',
        value: status?.not_started ?? 0,
        tone: 'idle',
        hint: 'Projects whose Status is Work Not Started.',
      },
      {
        label: 'Land Issue',
        value: status?.land_issue ?? 0,
        tone: 'wait',
        hint: 'Projects whose Status is Land Issue.',
      },
    ];
  });

  ngOnInit(): void {
    this.loadSavedReports();
    this.loadStats();
  }

  protected printDashboard(): void {
    window.print();
  }

  protected formatPresetDate(value: string): string {
    return displayReportDateTime(value);
  }

  protected presetSummary(item: InteractivePreset): string {
    const parts = [
      item.sheet_by_label || 'Custom sheets',
      `${item.column_count || 0} columns`,
      `${item.filter_count || 0} filters`,
    ];
    if (item.updated_date) {
      parts.push(`Updated ${this.formatPresetDate(item.updated_date)}`);
    }
    return parts.join(' · ');
  }

  protected fundWidth(item: ReportFundStat): string {
    return `${Math.max(4, (item.count / this.fundMax()) * 100)}%`;
  }

  protected openDistrict(name: string): void {
    void this.router.navigate(['/reports/register'], { queryParams: { district: name } });
  }

  @HostListener('document:click')
  protected closeHint(): void {
    this.openHint.set('');
  }

  protected toggleHint(label: string, event: Event): void {
    event.stopPropagation();
    this.openHint.update((current) => (current === label ? '' : label));
  }

  private loadSavedReports(): void {
    this.presetsLoading.set(true);
    this.api.interactivePresets().subscribe({
      next: (res) => {
        this.savedReports.set(res.items || []);
        this.presetsLoading.set(false);
      },
      error: () => {
        this.savedReports.set([]);
        this.presetsLoading.set(false);
      },
    });
  }

  private loadStats(): void {
    this.api.stats().subscribe({
      next: (s) => {
        this.stats.set(s);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load stats. Is the API running?');
      },
    });
  }
}
