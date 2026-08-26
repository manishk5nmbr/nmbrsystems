import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { CreateTeamMemberRequest, TeamMember, TeamRole } from '../gpms-models/team.model';

@Injectable({
  providedIn: 'root',
})
export class TeamService {
  private apiUrl = 'http://localhost:3001/api/oauth/team';

  constructor(private http: HttpClient) {}

  list(): Observable<{ results: TeamMember[] }> {
    return this.http.get<{ results: TeamMember[] }>(`${this.apiUrl}/`);
  }

  create(payload: CreateTeamMemberRequest): Observable<{ user: TeamMember }> {
    return this.http.post<{ user: TeamMember }>(`${this.apiUrl}/create/`, payload, {
      withCredentials: true,
    });
  }

  updateRole(id: number, role: TeamRole): Observable<{ user: TeamMember }> {
    return this.http.post<{ user: TeamMember }>(
      `${this.apiUrl}/${id}/update/`,
      { role },
      { withCredentials: true }
    );
  }

  setActive(id: number, isActive: boolean): Observable<{ user: TeamMember }> {
    return this.http.post<{ user: TeamMember }>(
      `${this.apiUrl}/${id}/update/`,
      { is_active: isActive },
      { withCredentials: true }
    );
  }
}
