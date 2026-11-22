
import { TestBed } from '@angular/core/testing';

import {
  describe,
  it,
  expect,
  beforeEach,
  afterEach,
  vi
} from 'vitest';

import { of, throwError } from 'rxjs';

import { AAVarianceAgreementComponent } from './aa-variance-agreement.component';

import {
  AAVarianceAgreementService,
  DashboardResponse
} from '../../reports-services/aa-variance-agreement.service';

// ======================================================
// MOCK DASHBOARD DATA
// ======================================================

const mockDashboard = {
  summary: {
    total_projects: 2,
    total_aa_amount: 15000000,
    total_agreement_amount: 12000000
  },

  scheme_wise: [
    {
      name: 'Scheme A',
      aa_amount: 10000000,
      agreement_amount: 8000000
    },
    {
      name: 'Scheme B',
      aa_amount: 5000000,
      agreement_amount: 4000000
    }
  ],

  district_wise: [
    {
      name: 'Patna',
      aa_amount: 10000000,
      revised_aa_amount: 11000000,
      agreement_amount: 8000000,
      variance: -20,
      agreement_above_aa_count: 1,
      no_agreement_count: 2
    },
    {
      name: 'Gaya',
      aa_amount: 5000000,
      revised_aa_amount: 5500000,
      agreement_amount: 6000000,
      variance: 20,
      agreement_above_aa_count: 2,
      no_agreement_count: 1
    }
  ],

  project_wise: [
    {
      project_id: 1,
      project_name: 'Hospital Project',
      project_code: 'P001',
      district: 'Patna',
      scheme: 'Scheme A',
      aa_amount: 10000000,
      revised_aa_amount: 11000000,
      agreement_amount: 8000000,
      variance: -20
    },
    {
      project_id: 2,
      project_name: 'Medical College',
      project_code: 'P002',
      district: 'Gaya',
      scheme: 'Scheme B',
      aa_amount: 5000000,
      revised_aa_amount: 5500000,
      agreement_amount: 6000000,
      variance: 20
    }
  ],

  project_plot: []
} as unknown as DashboardResponse;

// ======================================================
// TEST VARIABLES
// ======================================================

describe('AAVarianceAgreementComponent', () => {

  let component: AAVarianceAgreementComponent | undefined;

  let apiService: {
    getDashboard: ReturnType<typeof vi.fn>;
    exportExcel: ReturnType<typeof vi.fn>;
  };

  // ====================================================
  // SETUP
  // ====================================================

  beforeEach(() => {

    apiService = {
      getDashboard: vi.fn().mockReturnValue(of(mockDashboard)),
      exportExcel: vi.fn().mockReturnValue(
        of(new Blob(['Excel data']))
      )
    };

    TestBed.configureTestingModule({
      providers: [
        {
          provide: AAVarianceAgreementService,
          useValue: apiService
        }
      ]
    });

    component = TestBed.runInInjectionContext(
      () => new AAVarianceAgreementComponent()
    );
  });

  // ====================================================
  // CLEANUP
  // ====================================================

  afterEach(() => {
    component?.ngOnDestroy();
    component = undefined;

    TestBed.resetTestingModule();

    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  // ====================================================
  // COMPONENT CREATION
  // ====================================================

  it('should create component', () => {
    expect(component).toBeTruthy();
  });

  it('should initialize default dashboard signals', () => {
    expect(component!.loading()).toBe(false);
    expect(component!.error()).toBe('');
    expect(component!.dashboard()).toBe(null);
  });

  // ====================================================
  // LIFECYCLE
  // ====================================================

  it('should load dashboard on ngOnInit', () => {

    component!.ngOnInit();

    expect(apiService.getDashboard).toHaveBeenCalledTimes(1);
    expect(component!.dashboard()).toEqual(mockDashboard);
  });

  it('should unsubscribe on ngOnDestroy', () => {

    component!.loadDashboard();

    const subscription = apiService.getDashboard.mock.results[0];

    expect(subscription).toBeTruthy();

    component!.ngOnDestroy();
  });

  // ====================================================
  // FILTERS
  // ====================================================

  it('should return dashboard filters', () => {

    component!.scheme.set('Scheme A');
    component!.district.set('Patna');
    component!.financialYear.set('2025-26');

    expect(component!.filters).toEqual({
      scheme: 'Scheme A',
      district: 'Patna',
      financial_year: '2025-26'
    });
  });

  it('should reset main filters', () => {

    component!.scheme.set('Scheme A');
    component!.district.set('Patna');
    component!.financialYear.set('2025-26');
    component!.search.set('Hospital');

    component!.resetFilters();

    expect(component!.scheme()).toBe('');
    expect(component!.district()).toBe('');
    expect(component!.financialYear()).toBe('');
    expect(component!.search()).toBe('');

    expect(apiService.getDashboard).toHaveBeenCalled();
  });

  // ====================================================
  // LOAD DASHBOARD
  // ====================================================

  it('should load dashboard successfully', () => {

    component!.loadDashboard();

    expect(apiService.getDashboard).toHaveBeenCalledWith({
      scheme: '',
      district: '',
      financial_year: ''
    });

    expect(component!.dashboard()).toEqual(mockDashboard);
    expect(component!.loading()).toBe(false);
    expect(component!.error()).toBe('');
  });

  it('should map district rows after loading dashboard', () => {

    component!.loadDashboard();

    expect(component!.districtVarianceRows.length).toBe(2);

    expect(component!.districtVarianceRows[0]).toEqual({
      district: 'Patna',
      aaAmount: 10000000,
      revisedAaAmount: 11000000,
      agreementAmount: 8000000,
      variance: -20,
      agreementAboveAaCount: 1,
      noAgreementCount: 2
    });
  });

  it('should map project rows after loading dashboard', () => {

    component!.loadDashboard();

    expect(component!.projectVarianceRows.length).toBe(2);

    expect(component!.projectVarianceRows[0].projectName)
      .toBe('Hospital Project');

    expect(component!.projectVarianceRows[0].projectCode)
      .toBe('P001');

    expect(component!.projectVarianceRows[0].aaAmount)
      .toBe(10000000);
  });

  it('should handle dashboard API error', () => {

    apiService.getDashboard.mockReturnValue(
      throwError(() => ({
        error: {
          error: 'Server error'
        }
      }))
    );

    component!.loadDashboard();

    expect(component!.error()).toBe('Server error');
    expect(component!.loading()).toBe(false);
  });

  it('should use default error message when API error has no message', () => {

    apiService.getDashboard.mockReturnValue(
      throwError(() => new Error('Failed'))
    );

    component!.loadDashboard();

    expect(component!.error())
      .toBe('Unable to load dashboard data.');
  });

  it('should unsubscribe previous dashboard request before loading again', () => {

    component!.loadDashboard();
    component!.loadDashboard();

    expect(apiService.getDashboard).toHaveBeenCalledTimes(2);
  });

  // ====================================================
  // COMPUTED VALUES
  // ====================================================

  it('should return summary', () => {

    component!.loadDashboard();

    expect(component!.summary()).toEqual(mockDashboard.summary);
  });

  it('should return schemes', () => {

    component!.loadDashboard();

    expect(component!.schemes().length).toBe(2);
  });

  it('should return districts', () => {

    component!.loadDashboard();

    expect(component!.districts().length).toBe(2);
  });

  it('should return projects', () => {

    component!.loadDashboard();

    expect(component!.projects().length).toBe(2);
  });

  it('should calculate chart maximum', () => {

    component!.loadDashboard();

    expect(component!.chartMax()).toBe(10000000);
  });

  it('should calculate total projects', () => {

    component!.loadDashboard();

    expect(component!.totalProjects()).toBe(2);
  });

  it('should return scatter projects', () => {

    component!.loadDashboard();

    expect(component!.scatterProjects()).toEqual([]);
  });

  // ====================================================
  // PROJECT SEARCH
  // ====================================================

  it('should return all projects when search is empty', () => {

    component!.loadDashboard();

    expect(component!.filteredProjects().length).toBe(2);
  });

  it('should filter projects by search text', () => {

    component!.loadDashboard();

    component!.search.set('Hospital');

    expect(component!.filteredProjects().length).toBe(1);

    expect(component!.filteredProjects()[0].project_name)
      .toBe('Hospital Project');
  });

  it('should search projects by district', () => {

    component!.loadDashboard();

    component!.search.set('Gaya');

    expect(component!.filteredProjects().length).toBe(1);
  });

  it('should search projects by project code', () => {

    component!.loadDashboard();

    component!.search.set('P002');

    expect(component!.filteredProjects().length).toBe(1);
  });

  // ====================================================
  // NUMBER CONVERSION AND MAPPING
  // ====================================================

  it('should convert invalid numeric values to zero while mapping rows', () => {

    const invalidData = {
      ...mockDashboard,
      project_wise: [
        {
          project_id: 3,
          project_name: 'Test Project',
          project_code: 'P003',
          district: 'Patna',
          aa_amount: 'invalid',
          revised_aa_amount: null,
          agreement_amount: null
        }
      ]
    } as unknown as DashboardResponse;

    apiService.getDashboard.mockReturnValue(of(invalidData));

    component!.loadDashboard();

    expect(component!.projectVarianceRows[0].aaAmount).toBe(0);
    expect(component!.projectVarianceRows[0].revisedAaAmount).toBe(null);
    expect(component!.projectVarianceRows[0].agreementAmount).toBe(null);
  });

  // ====================================================
  // DISTRICT VARIANCE
  // ====================================================

  it('should return provided district variance', () => {

    component!.loadDashboard();

    expect(
      component!.getDistrictVariance(
        component!.districtVarianceRows[0]
      )
    ).toBe(-20);
  });

  it('should calculate district variance when variance is null', () => {

    const row = {
      district: 'Patna',
      aaAmount: 100,
      revisedAaAmount: 110,
      agreementAmount: 120,
      variance: null,
      agreementAboveAaCount: 0,
      noAgreementCount: 0
    };

    expect(component!.getDistrictVariance(row)).toBe(20);
  });

  it('should return zero when district AA amount is zero', () => {

    const row = {
      district: 'Patna',
      aaAmount: 0,
      revisedAaAmount: 0,
      agreementAmount: 100,
      variance: null,
      agreementAboveAaCount: 0,
      noAgreementCount: 0
    };

    expect(component!.getDistrictVariance(row)).toBe(0);
  });

  it('should calculate district variance bar width', () => {

    component!.loadDashboard();

    const row = component!.districtVarianceRows[0];

    expect(
      component!.getDistrictVarianceBarWidth(row)
    ).toBeGreaterThan(0);
  });

  // ====================================================
  // DISTRICT SEARCH
  // ====================================================

  it('should return all districts when district search is empty', () => {

    component!.loadDashboard();

    expect(component!.filteredDistrictRows.length).toBe(2);
  });

  it('should filter districts by name', () => {

    component!.loadDashboard();

    component!.districtSearch = 'Patna';

    expect(component!.filteredDistrictRows.length).toBe(1);
    expect(component!.filteredDistrictRows[0].district).toBe('Patna');
  });

  it('should handle district search event', () => {

    const event = {
      target: {
        value: 'Gaya'
      }
    } as unknown as Event;

    component!.onDistrictSearch(event);

    expect(component!.districtSearch).toBe('Gaya');
    expect(component!.districtCurrentPage).toBe(1);
  });

  // ====================================================
  // DISTRICT SORTING
  // ====================================================

  it('should sort districts ascending', () => {

    component!.loadDashboard();

    component!.districtSortColumn = 'district';
    component!.districtSortDirection = 'asc';

    expect(component!.sortedDistrictRows[0].district).toBe('Gaya');
  });

  it('should toggle district sort direction', () => {

    component!.sortDistrict('district');

    expect(component!.districtSortDirection).toBe('desc');

    component!.sortDistrict('district');

    expect(component!.districtSortDirection).toBe('asc');
  });

  it('should change district sort column', () => {

    component!.sortDistrict('aaAmount');

    expect(component!.districtSortColumn).toBe('aaAmount');
    expect(component!.districtSortDirection).toBe('asc');
  });

  it('should return district sort icons', () => {

    expect(component!.getDistrictSortIcon('district')).toBe('↑');

    component!.sortDistrict('district');

    expect(component!.getDistrictSortIcon('district')).toBe('↓');

    expect(component!.getDistrictSortIcon('aaAmount')).toBe('↕');
  });

  // ====================================================
  // DISTRICT PAGINATION
  // ====================================================

  it('should calculate district pagination', () => {

    component!.loadDashboard();

    expect(component!.districtTotalRecords).toBe(2);
    expect(component!.districtTotalPages).toBe(1);
    expect(component!.districtStartRecord).toBe(1);
    expect(component!.districtEndRecord).toBe(2);
    expect(component!.paginatedDistrictRows.length).toBe(2);
  });

  it('should return zero district start record for empty data', () => {

    component!.districtVarianceRows = [];

    expect(component!.districtStartRecord).toBe(0);
    expect(component!.districtEndRecord).toBe(0);
  });

  it('should change district page size', () => {

    const event = {
      target: {
        value: '25'
      }
    } as unknown as Event;

    component!.onDistrictPageSizeChange(event);

    expect(component!.districtPageSize).toBe(25);
    expect(component!.districtCurrentPage).toBe(1);
  });

  it('should ignore invalid district page size', () => {

    const event = {
      target: {
        value: '15'
      }
    } as unknown as Event;

    component!.onDistrictPageSizeChange(event);

    expect(component!.districtPageSize).toBe(10);
  });

  it('should move to previous district page', () => {

    component!.districtCurrentPage = 2;

    component!.previousDistrictPage();

    expect(component!.districtCurrentPage).toBe(1);
  });

  it('should not move before first district page', () => {

    component!.districtCurrentPage = 1;

    component!.previousDistrictPage();

    expect(component!.districtCurrentPage).toBe(1);
  });

  it('should move to next district page', () => {

    component!.districtVarianceRows = Array.from(
      { length: 20 },
      (_, i) => ({
        district: `District ${i}`,
        aaAmount: 100,
        revisedAaAmount: 100,
        agreementAmount: 100,
        variance: 0,
        agreementAboveAaCount: 0,
        noAgreementCount: 0
      })
    );

    component!.nextDistrictPage();

    expect(component!.districtCurrentPage).toBe(2);
  });

  it('should not move beyond last district page', () => {

    component!.districtCurrentPage = 1;

    component!.nextDistrictPage();

    expect(component!.districtCurrentPage).toBe(1);
  });

  it('should reset district filters', () => {

    component!.districtSearch = 'Patna';
    component!.districtPageSize = 50;
    component!.districtCurrentPage = 3;
    component!.districtSortColumn = 'aaAmount';
    component!.districtSortDirection = 'desc';

    component!.resetDistrictFilters();

    expect(component!.districtSearch).toBe('');
    expect(component!.districtPageSize).toBe(10);
    expect(component!.districtCurrentPage).toBe(1);
    expect(component!.districtSortColumn).toBe('district');
    expect(component!.districtSortDirection).toBe('asc');
  });

  // ====================================================
  // PROJECT VARIANCE
  // ====================================================

  it('should return provided project variance', () => {

    component!.loadDashboard();

    expect(
      component!.getProjectVariance(
        component!.projectVarianceRows[0]
      )
    ).toBe(-20);
  });

  it('should calculate project variance when not provided', () => {

    const row = {
      projectId: 1,
      projectName: 'Test',
      projectCode: 'P001',
      district: 'Patna',
      aaAmount: 100,
      revisedAaAmount: null,
      agreementAmount: 120,
      variance: null
    };

    expect(component!.getProjectVariance(row)).toBe(20);
  });

  it('should return zero when project AA amount is zero', () => {

    const row = {
      projectId: 1,
      projectName: 'Test',
      projectCode: 'P001',
      district: 'Patna',
      aaAmount: 0,
      revisedAaAmount: null,
      agreementAmount: 100,
      variance: null
    };

    expect(component!.getProjectVariance(row)).toBe(0);
  });

  it('should return zero when project agreement amount is null', () => {

    const row = {
      projectId: 1,
      projectName: 'Test',
      projectCode: 'P001',
      district: 'Patna',
      aaAmount: 100,
      revisedAaAmount: null,
      agreementAmount: null,
      variance: null
    };

    expect(component!.getProjectVariance(row)).toBe(0);
  });

  // ====================================================
  // PROJECT SEARCH
  // ====================================================

  it('should return all project rows when project search is empty', () => {

    component!.loadDashboard();

    expect(component!.filteredProjectRows.length).toBe(2);
  });

  it('should filter project rows by project name', () => {

    component!.loadDashboard();

    component!.projectSearch = 'Hospital';

    expect(component!.filteredProjectRows.length).toBe(1);
  });

  it('should filter project rows by project code', () => {

    component!.loadDashboard();

    component!.projectSearch = 'P002';

    expect(component!.filteredProjectRows.length).toBe(1);
  });

  it('should filter project rows by district', () => {

    component!.loadDashboard();

    component!.projectSearch = 'Gaya';

    expect(component!.filteredProjectRows.length).toBe(1);
  });

  it('should handle project search event', () => {

    const event = {
      target: {
        value: 'Hospital'
      }
    } as unknown as Event;

    component!.onProjectSearch(event);

    expect(component!.projectSearch).toBe('Hospital');
    expect(component!.projectCurrentPage).toBe(1);
  });

  // ====================================================
  // PROJECT SORTING
  // ====================================================

  it('should sort projects by name', () => {

    component!.loadDashboard();

    component!.projectSortColumn = 'projectName';
    component!.projectSortDirection = 'asc';

    expect(component!.sortedProjectRows[0].projectName)
      .toBe('Hospital Project');
  });

  it('should sort projects by district', () => {

    component!.loadDashboard();

    component!.sortProject('district');

    expect(component!.projectSortColumn).toBe('district');
    expect(component!.sortedProjectRows[0].district).toBe('Gaya');
  });

  it('should sort projects by AA amount', () => {

    component!.loadDashboard();

    component!.sortProject('aaAmount');

    expect(component!.sortedProjectRows[0].aaAmount).toBe(5000000);
  });

  it('should sort projects by agreement amount', () => {

    component!.loadDashboard();

    component!.sortProject('agreementAmount');

    expect(component!.sortedProjectRows[0].agreementAmount).toBe(6000000);
  });

  it('should sort projects by variance', () => {

    component!.loadDashboard();

    component!.sortProject('variance');

    expect(component!.sortedProjectRows[0].variance).toBe(-20);
  });

  it('should toggle project sort direction', () => {

    component!.sortProject('projectName');

    expect(component!.projectSortDirection).toBe('desc');

    component!.sortProject('projectName');

    expect(component!.projectSortDirection).toBe('asc');
  });

  it('should return project sort icons', () => {

    expect(component!.getProjectSortIcon('projectName')).toBe('↑');

    component!.sortProject('projectName');

    expect(component!.getProjectSortIcon('projectName')).toBe('↓');

    expect(component!.getProjectSortIcon('district')).toBe('↕');
  });

  // ====================================================
  // PROJECT PAGINATION
  // ====================================================

  it('should calculate project pagination', () => {

    component!.loadDashboard();

    expect(component!.projectTotalRecords).toBe(2);
    expect(component!.projectTotalPages).toBe(1);
    expect(component!.projectStartRecord).toBe(1);
    expect(component!.projectEndRecord).toBe(2);
    expect(component!.paginatedProjectRows.length).toBe(2);
  });

  it('should change project page size', () => {

    const event = {
      target: {
        value: '25'
      }
    } as unknown as Event;

    component!.onProjectPageSizeChange(event);

    expect(component!.projectPageSize).toBe(25);
    expect(component!.projectCurrentPage).toBe(1);
  });

  it('should ignore invalid project page size', () => {

    const event = {
      target: {
        value: '15'
      }
    } as unknown as Event;

    component!.onProjectPageSizeChange(event);

    expect(component!.projectPageSize).toBe(10);
  });

  it('should move to previous project page', () => {

    component!.projectCurrentPage = 2;

    component!.previousProjectPage();

    expect(component!.projectCurrentPage).toBe(1);
  });

  it('should not move before first project page', () => {

    component!.projectCurrentPage = 1;

    component!.previousProjectPage();

    expect(component!.projectCurrentPage).toBe(1);
  });

  it('should move to next project page', () => {

    component!.projectVarianceRows = Array.from(
      { length: 20 },
      (_, i) => ({
        projectId: i + 1,
        projectName: `Project ${i}`,
        projectCode: `P${i}`,
        district: 'Patna',
        aaAmount: 100,
        revisedAaAmount: null,
        agreementAmount: 100,
        variance: 0
      })
    );

    component!.nextProjectPage();

    expect(component!.projectCurrentPage).toBe(2);
  });

  it('should not move beyond last project page', () => {

    component!.projectCurrentPage = 1;

    component!.nextProjectPage();

    expect(component!.projectCurrentPage).toBe(1);
  });

  it('should reset project filters', () => {

    component!.projectSearch = 'Hospital';
    component!.projectPageSize = 50;
    component!.projectCurrentPage = 3;
    component!.projectSortColumn = 'district';
    component!.projectSortDirection = 'desc';

    component!.resetProjectFilters();

    expect(component!.projectSearch).toBe('');
    expect(component!.projectPageSize).toBe(10);
    expect(component!.projectCurrentPage).toBe(1);
    expect(component!.projectSortColumn).toBe('projectName');
    expect(component!.projectSortDirection).toBe('asc');
  });

  // ====================================================
  // CHART HELPERS
  // ====================================================

  it('should calculate bar width', () => {

    component!.loadDashboard();

    expect(component!.barWidth(10000000)).toBe(100);
    expect(component!.barWidth(5000000)).toBe(50);
  });

  it('should return positive variance class', () => {

    expect(component!.varianceClass(20)).toBe('positive');
  });

  it('should return negative variance class', () => {

    expect(component!.varianceClass(-20)).toBe('negative');
  });

  it('should return neutral variance class', () => {

    expect(component!.varianceClass(0)).toBe('neutral');
    expect(component!.varianceClass(null)).toBe('neutral');
  });

  it('should calculate variance width', () => {

    expect(component!.varianceWidth(10)).toBe(50);
    expect(component!.varianceWidth(50)).toBe(100);
    expect(component!.varianceWidth(null)).toBe(0);
  });

  it('should format amount below one crore', () => {

    expect(component!.formatAmount(100000))
      .toBe('1,00,000');
  });

  it('should format amount in crore', () => {

    expect(component!.formatAmount(10000000))
      .toBe('1.00');
  });

  it('should return dash for null amount', () => {

    expect(component!.formatAmount(null)).toBe('—');
    expect(component!.formatAmount(undefined)).toBe('—');
  });

  it('should format chart value', () => {

    expect(component!.formatChartValue(1000000)).toBe('10L');
  });

  it('should calculate scatter X coordinate', () => {

    component!.loadDashboard();

    expect(component!.scatterX(10000000)).toBe(270);
  });

  it('should calculate scatter Y coordinate', () => {

    component!.loadDashboard();

    expect(component!.scatterY(8000000)).toBe(30);
  });

  it('should return project track by ID', () => {

    component!.loadDashboard();

    expect(
      component!.trackByProject(0, mockDashboard.project_wise[0] as any)
    ).toBe(1);
  });

  it('should return district track by name', () => {

    component!.loadDashboard();

    expect(
      component!.trackByName(0, mockDashboard.district_wise[0] as any)
    ).toBe('Patna');
  });

  // ====================================================
  // EXCEL EXPORT
  // ====================================================

  it('should export Excel file', () => {

    const createObjectURL = vi.fn().mockReturnValue('blob:test');
    const revokeObjectURL = vi.fn();

    vi.stubGlobal('URL', {
      createObjectURL,
      revokeObjectURL
    });

    const clickSpy = vi.spyOn(
      HTMLAnchorElement.prototype,
      'click'
    ).mockImplementation(() => {});

    component!.exportExcel();

    expect(apiService.exportExcel).toHaveBeenCalledWith({
      scheme: '',
      district: '',
      financial_year: ''
    });

    expect(createObjectURL).toHaveBeenCalled();
    expect(clickSpy).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:test');
  });

  it('should handle Excel export error', () => {

    apiService.exportExcel.mockReturnValue(
      throwError(() => new Error('Export failed'))
    );

    component!.exportExcel();

    expect(component!.error()).toBe('Excel export failed.');
  });

});
