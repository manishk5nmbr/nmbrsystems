// record-audit.service.ts
import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { tap } from 'rxjs/operators';
import { API_ORIGIN } from '../../../shared/api-origin';

export interface RecordAudit {
  [key: string]: unknown; // Replace with the fields returned by serialize_audit()
}

export interface RestoreAuditResponse {
  audit: any;
  record_id: number;
}

export interface RecordAuditResponse {
  items: RecordAudit[];
  count: number;
}

export interface RecordAuditFilters {
  table?: string | undefined;
  record_id?: number | undefined;
  action?: string | undefined;
  limit?: number | undefined;
  page?: number | undefined;
}

export interface RecordAudit {
  id: number;
  table_name: string;
  model_label: string;
  record_id: number;
  action: string;
  snapshot: any;
  actor_id: number | null;
  actor_name: string;
  created_on: string;
  restored_on: string | null;
  restored_by_id: number | null;
  restored_by_name: string;
}

@Injectable({ providedIn: 'root' })
export class ReportAuditService {
  private readonly apiUrl = `${API_ORIGIN}/api/app/report-gen/audits/`;

  constructor(private http: HttpClient) {}

  list(filters: RecordAuditFilters = {}): Observable<RecordAuditResponse> {
    let params = new HttpParams();

    if (filters.table?.trim()) {
      params = params.set('table', filters.table.trim());
    }
    if (filters.record_id != null) {
      params = params.set('record_id', filters.record_id);
    }
    if (filters.action?.trim()) {
      params = params.set('action', filters.action.trim());
    }
    if (filters.limit != null) {
      params = params.set('limit', filters.limit);
    }

    if (filters.page) {
      params = params.set('page', filters.page);
    }

    return this.http.get<RecordAuditResponse>(
      this.apiUrl,
      { params,withCredentials: true },
    );
  }

  restoreAudit(auditId: number): Observable<RestoreAuditResponse> {
    return this.http.post<RestoreAuditResponse>(
      `${this.apiUrl}${auditId}/restore/`,
      {},
      { withCredentials: true },
    );
  }
}
