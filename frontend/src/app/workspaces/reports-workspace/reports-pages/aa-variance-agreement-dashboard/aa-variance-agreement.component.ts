
import {
  Component,
  OnInit,
  OnDestroy,
  inject,
  signal,
  computed
} from '@angular/core';

import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Subscription } from 'rxjs';

import {
  AAVarianceAgreementService,
  DashboardResponse,
  DashboardFilters,
  DashboardGroup,
  ProjectRow
} from '../../reports-services/aa-variance-agreement.service';

export interface DistrictVarianceRow {
  district: string;
  aaAmount: number;
  revisedAaAmount: number;
  agreementAmount: number;
  variance: number | null;
  agreementAboveAaCount: number;
  noAgreementCount: number;
}

type DistrictSortColumn =
  | 'district'
  | 'aaAmount'
  | 'revisedAaAmount'
  | 'agreementAmount'
  | 'variance'
  | 'agreementAboveAaCount'
  | 'noAgreementCount';


interface ProjectVarianceRow {
  projectId: number;
  projectName: string;
  projectCode: string;
  district: string;
  aaAmount: number;
  revisedAaAmount: number | null;
  agreementAmount: number | null;
  variance: number | null;
}

type ProjectSortColumn =
  | 'projectName'
  | 'district'
  | 'aaAmount'
  | 'agreementAmount'
  | 'variance';

// ======================================================
// COMPONENT
// ======================================================

@Component({
  selector: 'app-aa-variance-agreement-dashboard',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule
  ],
  templateUrl: './aa-variance-agreement.component.html',
  styleUrls: [
    './aa-variance-agreement.component.scss'
  ]
})
export class AAVarianceAgreementComponent
  implements OnInit, OnDestroy {

  private readonly api = inject(AAVarianceAgreementService);

  private subscription?: Subscription;

  // ====================================================
  // DASHBOARD STATE
  // ====================================================

  loading = signal(false);
  error = signal('');

  dashboard = signal<DashboardResponse | null>(null);

  scheme = signal('');
  district = signal('');
  financialYear = signal('');

  search = signal('');

  // ====================================================
  // DASHBOARD COMPUTED DATA
  // ====================================================

  readonly summary = computed(
    () => this.dashboard()?.summary
  );

  readonly schemes = computed(
    () => this.dashboard()?.scheme_wise ?? []
  );

  readonly districts = computed(
    () => this.dashboard()?.district_wise ?? []
  );

  readonly projects = computed(
    () => this.dashboard()?.project_wise ?? []
  );

  readonly chartMax = computed(() => {
    const values = this.schemes().flatMap(item => [
      Number(item.aa_amount) || 0,
      Number(item.agreement_amount) || 0
    ]);

    return Math.max(1, ...values);
  });

  readonly filteredProjects = computed(() => {
    const query = this.search().trim().toLowerCase();

    if (!query) {
      return this.projects();
    }

    return this.projects().filter(project =>
      project.project_name?.toLowerCase().includes(query) ||
      project.district?.toLowerCase().includes(query) ||
      project.scheme?.toLowerCase().includes(query) ||
      project.project_code?.toLowerCase().includes(query)
    );
  });

  readonly totalProjects = computed(
    () => this.projects().length
  );

  readonly scatterProjects = computed(
    () => this.dashboard()?.project_plot ?? []
  );

  // ====================================================
  // DISTRICT TABLE STATE
  // ====================================================

  districtVarianceRows: DistrictVarianceRow[] = [];

  districtSearch = '';

  districtPageSize = 10;
  districtCurrentPage = 1;

  districtSortColumn: DistrictSortColumn = 'district';

  districtSortDirection: 'asc' | 'desc' = 'asc';

  // ====================================================
  // PROJECT TABLE STATE
  // ====================================================

  projectVarianceRows: ProjectVarianceRow[] = [];

  projectSearch = '';

  projectPageSize = 10;
  projectCurrentPage = 1;

  projectSortColumn: ProjectSortColumn = 'projectName';

  projectSortDirection: 'asc' | 'desc' = 'asc';

  districtVarianceMaxAbs = 1;

  // ====================================================
  // LIFECYCLE
  // ====================================================

  ngOnInit(): void {
    this.loadDashboard();
  }

  ngOnDestroy(): void {
    this.subscription?.unsubscribe();
  }

  // ====================================================
  // API FILTERS
  // ====================================================

  get filters(): DashboardFilters {
    return {
      scheme: this.scheme(),
      district: this.district(),
      financial_year: this.financialYear()
    };
  }

  // ====================================================
  // LOAD DASHBOARD
  // ====================================================
  loadDashboard(): void {

      this.subscription?.unsubscribe();

      this.loading.set(true);
      this.error.set('');

      this.subscription = this.api
        .getDashboard(this.filters)
        .subscribe({

          next: data => {
            
            this.dashboard.set(data);

            // District-wise mapping
            this.mapDistrictRows(data.district_wise ?? []);

            // Project-wise mapping
            this.mapProjectRows(data.project_wise ?? []);

            // Reset pagination after API filters change
            this.districtCurrentPage = 1;
            this.projectCurrentPage = 1;

            this.loading.set(false);
          },

          error: err => {

            console.error('Dashboard API error:', err);

            this.error.set(
              err?.error?.error ||
              'Unable to load dashboard data.'
            );

            this.loading.set(false);
          }
        });
  }

  // ====================================================
  // API DATA MAPPING
  // ====================================================

  private toNumber(value: unknown): number {
    const result = Number(value);
    return Number.isFinite(result) ? result : 0;
  }

  private mapProjectRows(rows: ProjectRow[]): void {

    this.projectVarianceRows = rows.map(item => {

      const raw = item as ProjectRow & {
        variance?: number | null;
        variance_percent?: number | null;
      };

      return {
        projectId: item.project_id,
        projectCode: String(item.project_code ?? ''),
        projectName: String(item.project_name ?? ''),
        district: String(item.district ?? ''),

        aaAmount: this.toNumber(item.aa_amount),

        revisedAaAmount:
          item.revised_aa_amount == null
            ? null
            : this.toNumber(item.revised_aa_amount),

        agreementAmount:
          item.agreement_amount == null
            ? null
            : this.toNumber(item.agreement_amount),

        variance:
          raw.variance_percent != null
            ? this.toNumber(raw.variance_percent)
            : raw.variance != null
              ? this.toNumber(raw.variance)
              : null
      };
    });
  }
  
  private mapDistrictRows(rows: DashboardGroup[]): void {

    this.districtVarianceRows = rows.map(item => {

      const raw = item as DashboardGroup & {
        revised_aa_amount?: number | null;
        variance?: number | null;
        variance_percent?: number | null;
        agreement_above_aa?: number | null;
        no_agreement?: number | null;
        agreement_above_aa_count?: number | null;
        no_agreement_count?: number | null;
      };

      return {
        district: String(item.name ?? ''),

        aaAmount: this.toNumber(item.aa_amount),

        revisedAaAmount: this.toNumber(raw.revised_aa_amount),

        agreementAmount: this.toNumber(item.agreement_amount),

        variance: raw.variance_percent != null
          ? this.toNumber(raw.variance_percent)
          : raw.variance != null
            ? this.toNumber(raw.variance)
            : null,

        agreementAboveAaCount: this.toNumber(
          raw.agreement_above_aa_count ?? raw.agreement_above_aa
        ),

        noAgreementCount: this.toNumber(
          raw.no_agreement_count ?? raw.no_agreement
        )
      };
    });

    this.districtVarianceMaxAbs = Math.max(
      1,
      ...this.districtVarianceRows.map(row =>
        Math.abs(this.getDistrictVariance(row))
      )
    );
  }
  
  getDistrictVarianceBarWidth(
    row: DistrictVarianceRow
  ): number {

    const variance = Math.abs(
      this.getDistrictVariance(row)
    );

    const maxVariance = this.districtVarianceMaxAbs || 1;

    // Maximum bar width is 48% of the complete track.
    return Math.min(
      (variance / maxVariance) * 48,
      48
    );
  }
  
  // ====================================================
  // RESET MAIN DASHBOARD FILTERS
  // ====================================================

  resetFilters(): void {

    this.scheme.set('');
    this.district.set('');
    this.financialYear.set('');
    this.search.set('');

    this.resetDistrictFilters();
    this.resetProjectFilters();

    this.loadDashboard();
  }

  // ====================================================
  // EXCEL EXPORT
  // ====================================================

  exportExcel(): void {

    this.api.exportExcel(this.filters).subscribe({

      next: blob => {

        const url = window.URL.createObjectURL(blob);

        const anchor = document.createElement('a');

        anchor.href = url;

        anchor.download =
          'Administrative_Approval_Agreement.xlsx';

        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();

        window.URL.revokeObjectURL(url);
      },

      error: err => {

        console.error('Excel export error:', err);

        this.error.set('Excel export failed.');
      }

    });
  }

  // ====================================================
  // CHART HELPERS
  // ====================================================

  barWidth(value: number): number {
    const values = this.schemes();

    const maxValue = Math.max(
      ...values.flatMap(item => [
        item.aa_amount,
        item.agreement_amount
      ]),
      1
    );

    return (Number(value) / maxValue) * 100;
  }

  varianceClass(value: number | null): string {

    if (value === null || value === 0) {
      return 'neutral';
    }

    return value > 0 ? 'positive' : 'negative';
  }

  formatAmount(value: number | null | undefined): string {

    if (value === null || value === undefined) {
      return '—';
    }

    if(value < 10000000) {
      return this.toNumber(value).toLocaleString('en-IN', {
        maximumFractionDigits: 2
      });
    } else { 
      return (value / 10000000).toLocaleString('en-IN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
      });
    }
  }

  formatChartValue(value: number): string {

    return new Intl.NumberFormat('en-IN', {
      notation: 'compact',
      maximumSignificantDigits: 3
    }).format(value);
  }

  varianceWidth(value: number | null): number {

    return Math.min(
      100,
      Math.abs(value ?? 0) * 5
    );
  }

  trackByName(
    index: number,
    item: DashboardGroup
  ): string {
    return item.name;
  }

  trackByProject(
    index: number,
    item: ProjectRow
  ): number {
    return item.project_id;
  }

  // ====================================================
  // SCATTER CHART
  // ====================================================

  scatterX(value: number): number {

    const max = Math.max(
      1,
      ...this.projects().map(project =>
        this.toNumber(project.aa_amount)
      )
    );

    return 35 + (this.toNumber(value) / max) * 235;
  }

  scatterY(value: number): number {

    const max = Math.max(
      1,
      ...this.projects()
        .filter(project => project.agreement_amount !== null)
        .map(project =>
          this.toNumber(project.agreement_amount)
        )
    );

    return 155 - (this.toNumber(value) / max) * 125;
  }

  // ====================================================
  // DISTRICT SEARCH
  // ====================================================

  get filteredDistrictRows(): DistrictVarianceRow[] {

    const query = this.districtSearch
      .trim()
      .toLowerCase();

    if (!query) {
      return this.districtVarianceRows;
    }

    return this.districtVarianceRows.filter(row =>
      row.district.toLowerCase().includes(query)
    );
  }

  // ====================================================
  // DISTRICT VARIANCE
  // ====================================================
  getDistrictVariance(
    row: DistrictVarianceRow
  ): number {

    if (row.variance !== null && row.variance !== undefined) {
      return Number(row.variance);
    }

    if (!row.aaAmount) {
      return 0;
    }

    return (
      (row.agreementAmount - row.aaAmount) /
      row.aaAmount
    ) * 100;
  }
  
  // ====================================================
  // DISTRICT SORTING
  // ====================================================

  get sortedDistrictRows(): DistrictVarianceRow[] {

    return [...this.filteredDistrictRows].sort((a, b) => {

      let comparison = 0;

      switch (this.districtSortColumn) {

        case 'district':
          comparison = a.district.localeCompare(b.district);
          break;

        case 'aaAmount':
          comparison = a.aaAmount - b.aaAmount;
          break;

        case 'agreementAmount':
          comparison =
            a.agreementAmount - b.agreementAmount;
          break;

        case 'variance':
          comparison =
            this.getDistrictVariance(a) -
            this.getDistrictVariance(b);
          break;
      }

      return this.districtSortDirection === 'asc'
        ? comparison
        : -comparison;

    });
  }

  // ====================================================
  // DISTRICT PAGINATION
  // ====================================================

  get districtTotalRecords(): number {
    return this.filteredDistrictRows.length;
  }

  get districtTotalPages(): number {

    return Math.max(
      1,
      Math.ceil(
        this.districtTotalRecords / this.districtPageSize
      )
    );
  }

  get paginatedDistrictRows(): DistrictVarianceRow[] {

    const start =
      (this.districtCurrentPage - 1) *
      this.districtPageSize;

    return this.sortedDistrictRows.slice(
      start,
      start + this.districtPageSize
    );
  }

  get districtStartRecord(): number {

    return this.districtTotalRecords === 0
      ? 0
      : (this.districtCurrentPage - 1) *
        this.districtPageSize + 1;
  }

  get districtEndRecord(): number {

    return Math.min(
      this.districtCurrentPage * this.districtPageSize,
      this.districtTotalRecords
    );
  }

  sortDistrict(column: DistrictSortColumn): void {

    if (this.districtSortColumn === column) {

      this.districtSortDirection =
        this.districtSortDirection === 'asc'
          ? 'desc'
          : 'asc';

    } else {

      this.districtSortColumn = column;
      this.districtSortDirection = 'asc';
    }

    this.districtCurrentPage = 1;
  }

  getDistrictSortIcon(column: DistrictSortColumn): string {

    if (this.districtSortColumn !== column) {
      return '↕';
    }

    return this.districtSortDirection === 'asc'
      ? '↑'
      : '↓';
  }

  onDistrictSearch(event: Event): void {

    const target = event.target as HTMLInputElement;

    this.districtSearch = target.value;
    this.districtCurrentPage = 1;
  }

  onDistrictPageSizeChange(event: Event): void {

    const target = event.target as HTMLSelectElement;

    const size = Number(target.value);

    if ([10, 25, 50, 100].includes(size)) {
      this.districtPageSize = size;
    }

    this.districtCurrentPage = 1;
  }

  previousDistrictPage(): void {

    if (this.districtCurrentPage > 1) {
      this.districtCurrentPage--;
    }
  }

  nextDistrictPage(): void {

    if (this.districtCurrentPage < this.districtTotalPages) {
      this.districtCurrentPage++;
    }
  }

  resetDistrictFilters(): void {

    this.districtSearch = '';
    this.districtPageSize = 10;
    this.districtCurrentPage = 1;

    this.districtSortColumn = 'district';
    this.districtSortDirection = 'asc';
  }

  // ====================================================
  // PROJECT SEARCH
  // ====================================================

  get filteredProjectRows(): ProjectVarianceRow[] {

    const query = this.projectSearch.trim().toLowerCase();

    if (!query) {
      return this.projectVarianceRows;
    }

    return this.projectVarianceRows.filter(row =>
      row.projectName.toLowerCase().includes(query) ||
      row.projectCode.toLowerCase().includes(query) ||
      row.district.toLowerCase().includes(query)
    );
  }

  // ====================================================
  // PROJECT VARIANCE
  // ====================================================

  getProjectVariance(
    row: ProjectVarianceRow
  ): number {

    if (row.variance !== null && row.variance !== undefined) {
      return Number(row.variance);
    }

    if (
      !row.aaAmount ||
      row.agreementAmount === null
    ) {
      return 0;
    }

    return (
      (row.agreementAmount - row.aaAmount) /
      row.aaAmount
    ) * 100;
  }

  
  // ====================================================
  // PROJECT SORTING
  // ====================================================

  get sortedProjectRows(): ProjectVarianceRow[] {

    return [...this.filteredProjectRows].sort((a, b) => {

      let comparison = 0;

      switch (this.projectSortColumn) {

        case 'projectName':
          comparison =
            a.projectName.localeCompare(b.projectName);
          break;

        case 'district':
          comparison =
            a.district.localeCompare(b.district);
          break;

        case 'aaAmount':
          comparison =
            a.aaAmount - b.aaAmount;
          break;

        case 'agreementAmount':
          comparison =
            (a.agreementAmount ?? 0) - (b.agreementAmount ?? 0);
          break;

        case 'variance':
          comparison =
            this.getProjectVariance(a) -
            this.getProjectVariance(b);
          break;
      }

      return this.projectSortDirection === 'asc'
        ? comparison
        : -comparison;

    });
  }

  // ====================================================
  // PROJECT PAGINATION
  // ====================================================
  get projectTotalPages(): number {
    return Math.max(
      1,
      Math.ceil(
        this.projectTotalRecords / this.projectPageSize
      )
    );
  }

  get projectStartRecord(): number {
    return this.projectTotalRecords === 0
      ? 0
      : (this.projectCurrentPage - 1) *
          this.projectPageSize + 1;
  }

  get projectEndRecord(): number {
    return Math.min(
      this.projectCurrentPage * this.projectPageSize,
      this.projectTotalRecords
    );
  }
  get projectTotalRecords(): number {
    return this.filteredProjectRows.length;
  }

  get paginatedProjectRows(): ProjectVarianceRow[] {

    const start =
      (this.projectCurrentPage - 1) *
      this.projectPageSize;

    return this.sortedProjectRows.slice(
      start,
      start + this.projectPageSize
    );
  }

  sortProject(column: ProjectSortColumn): void {

    if (this.projectSortColumn === column) {

      this.projectSortDirection =
        this.projectSortDirection === 'asc'
          ? 'desc'
          : 'asc';

    } else {

      this.projectSortColumn = column;
      this.projectSortDirection = 'asc';
    }

    this.projectCurrentPage = 1;
  }

  getProjectSortIcon(column: ProjectSortColumn): string {

    if (this.projectSortColumn !== column) {
      return '↕';
    }

    return this.projectSortDirection === 'asc'
      ? '↑'
      : '↓';
  }

  onProjectSearch(event: Event): void {

    const target = event.target as HTMLInputElement;

    this.projectSearch = target.value;
    this.projectCurrentPage = 1;
  }

  onProjectPageSizeChange(event: Event): void {

    const target = event.target as HTMLSelectElement;

    const size = Number(target.value);

    if ([10, 25, 50, 100].includes(size)) {
      this.projectPageSize = size;
    }

    this.projectCurrentPage = 1;
  }

  previousProjectPage(): void {

    if (this.projectCurrentPage > 1) {
      this.projectCurrentPage--;
    }
  }

  nextProjectPage(): void {

    if (this.projectCurrentPage < this.projectTotalPages) {
      this.projectCurrentPage++;
    }
  }

  resetProjectFilters(): void {

    this.projectSearch = '';
    this.projectPageSize = 10;
    this.projectCurrentPage = 1;

    this.projectSortColumn = 'projectName';
    this.projectSortDirection = 'asc';
  }

  /*scatterProjects(): ProjectRow[] {
    return this.projectRows.filter(p =>
      p.agreement_amount !== null &&
      p.agreement_amount !== undefined &&
      Number.isFinite(Number(p.agreement_amount)) &&
      Number.isFinite(Number(p.aa_amount)) &&
      Number(p.aa_amount) > 0
    );
  }*/
  
}
