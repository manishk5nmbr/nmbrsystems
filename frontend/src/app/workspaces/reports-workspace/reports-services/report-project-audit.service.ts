
import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { tap } from 'rxjs/operators';
import { API_ORIGIN } from '../../../shared/api-origin';

export interface ProjectAuditResponse {
  items: ProjectAudit[];
  count: number;
  page?: number;
}

export interface ProjectAuditFilters {
  columns?: string | undefined;
  action?: string | undefined;
  limit?: number | undefined;
  page?: number | undefined;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
}

export interface ProjectAudit {
  id: number;
  action: string;
  columns:string;
  new_columns_val: string;
  old_columns_val:string;
  updated_by: string;
  updated_on: string | null;
}

@Injectable({ providedIn: 'root' })
export class ReportProjectAuditService {
  private readonly apiUrl = `${API_ORIGIN}/api/app/report-gen`;

  constructor(private http: HttpClient) {}

  projectAuditList(filters: ProjectAuditFilters = {}): Observable<ProjectAuditResponse> {
    let params = new HttpParams();

    if (filters.columns?.trim()) {
      params = params.set('columns', filters.columns.trim());
    }
    if (filters.action?.trim()) {
      params = params.set('action', filters.action.trim());
    }
    if (filters.limit != null) {
      params = params.set('limit', filters.limit);
    }
    if (filters.sort_by) {
      params = params.set('sort_by', filters.sort_by);
    }
    if (filters.sort_order) {
      params = params.set('sort_order', filters.sort_order);
    }

    if (filters.page) {
      params = params.set('page', filters.page);
    }

    return this.http.get<ProjectAuditResponse>(
      `${this.apiUrl}/project-audits/`,
      { params,withCredentials: true },
    );
  }
}
