import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { API_ORIGIN } from '../../../shared/api-origin';

export interface DashboardSummary {
  total_projects: number;
  total_aa_amount: number;
  total_agreement_amount: number;
  tender_saving_amount: number;
  tender_saving_percent: number;
  agreement_above_aa_count: number;
  no_agreement_count: number;
}

export interface DashboardGroup {
  name: string;
  projects: number;
  aa_amount: number;
  revised_aa_amount: number;
  agreement_amount: number;
  agreement_above_aa: number;
  no_agreement: number;
  variance_percent: number | null;
}

export interface ProjectRow {
  project_id: number;
  project_code: string;
  project_name: string;
  scheme: string;
  scheme_id: number | null;
  district: string;
  district_id: number | null;
  aa_amount: number;
  revised_aa_amount: number | null;
  agreement_amount: number | null;
  variance_amount: number;
  variance_percent: number | null;
  agreement_above_aa: boolean;
  has_agreement: boolean;
  aa_date: string | null;
}

export interface DashboardResponse {
  summary: DashboardSummary;
  scheme_wise: DashboardGroup[];
  district_wise: DashboardGroup[];
  project_wise: ProjectRow[];
  project_plot: ProjectRow[];
  filters: {
    schemes: {
      id: number;
      name_en: string;
    }[];

    districts: {
      id: number;
      name_en: string;
    }[];

    financial_years: string[];
  };
}

export interface DashboardFilters {
  scheme: string;
  district: string;
  financial_year: string;
}

@Injectable({
  providedIn: 'root'
})
export class AAVarianceAgreementService {

  private readonly http = inject(HttpClient);

  private readonly baseUrl =
    '/api/app/report-gen/';

  getDashboard(
    filters: DashboardFilters
  ): Observable<DashboardResponse> {

    let params = new HttpParams();

    if (filters.scheme) {
      params = params.set('scheme', filters.scheme);
    }

    if (filters.district) {
      params = params.set('district', filters.district);
    }
    
    if (filters.financial_year) {
      params = params.set(
        'financial_year',
        filters.financial_year
      );
    }
    
    return this.http.get<DashboardResponse>(
      `${API_ORIGIN}${this.baseUrl}aa-variance-agreement-dashboard/`,
      { params,withCredentials: true  }
    );
  }

  exportExcel(
    filters: DashboardFilters
  ): Observable<Blob> {

    let params = new HttpParams();

    if (filters.scheme) {
      params = params.set('scheme', filters.scheme);
    }

    if (filters.district) {
      params = params.set('district', filters.district);
    }

    if (filters.financial_year) {
      params = params.set(
        'financial_year',
        filters.financial_year
      );
    }

    return this.http.get(
      `${API_ORIGIN}${this.baseUrl}aa-variance-agreement-dashboard-export/`,
      {
        params,
        responseType: 'blob',
        withCredentials: true
      }
    );
  }
}