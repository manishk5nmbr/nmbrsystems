import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { API_ORIGIN } from '../../../shared/api-origin';
import { CreateTeamMemberRequest, TeamMember, TeamRole } from '../gpms-models/team.model';

@Injectable({
  providedIn: 'root',
})
export class TeamService {
  private readonly apiUrl = `${API_ORIGIN}/api/oauth/team`;

  constructor(private http: HttpClient) {}

  list(): Observable<{ results: TeamMember[] }> {
    return this.http.get<{ results: TeamMember[] }>(`${this.apiUrl}/`, {
      withCredentials: true,
    });
  }

  create(payload: CreateTeamMemberRequest): Observable<{ user: TeamMember }> {
    return this.http.post<{ user: TeamMember }>(`${this.apiUrl}/create/`, payload, {
      withCredentials: true,
    });
  }

  update(
    id: number,
    payload: Partial<Pick<TeamMember, 'role' | 'is_active' | 'can_access_gpms' | 'can_access_reports'>>,
  ): Observable<{ user: TeamMember }> {
    return this.http.post<{ user: TeamMember }>(`${this.apiUrl}/${id}/update/`, payload, {
      withCredentials: true,
    });
  }

  updateRole(id: number, role: TeamRole): Observable<{ user: TeamMember }> {
    return this.update(id, { role });
  }

  setActive(id: number, isActive: boolean): Observable<{ user: TeamMember }> {
    return this.update(id, { is_active: isActive });
  }

  accessCatalog() {
    return this.http.get<{
      modules: { key: string; name: string }[];
      districts: { id: number; name: string }[];
      users: TeamMember[];
    }>(`${this.apiUrl.replace(/\/team$/, '')}/access/`, { withCredentials: true });
  }

  saveAccess(
    id: number,
    payload: {
      district_ids: number[];
      modules: string[];
      can_view: boolean;
      can_add: boolean;
      can_edit: boolean;
      can_delete: boolean;
      edit_always: boolean;
      edit_days: number | null;
      delete_always: boolean;
      delete_days: number | null;
    },
  ) {
    return this.http.post<{ user: TeamMember }>(
      `${this.apiUrl.replace(/\/team$/, '')}/access/${id}/`,
      payload,
      { withCredentials: true },
    );
  }

  remove(id: number): Observable<{ ok: boolean }> {
    return this.http.post<{ ok: boolean }>(
      `${this.apiUrl}/${id}/remove/`,
      {},
      { withCredentials: true },
    );
  }
}
