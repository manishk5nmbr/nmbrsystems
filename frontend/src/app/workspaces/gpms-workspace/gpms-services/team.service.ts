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

  remove(id: number): Observable<{ ok: boolean }> {
    return this.http.post<{ ok: boolean }>(
      `${this.apiUrl}/${id}/remove/`,
      {},
      { withCredentials: true },
    );
  }
}
