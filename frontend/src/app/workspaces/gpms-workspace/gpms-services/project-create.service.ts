import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { API_ORIGIN } from '../../../shared/api-origin';

export interface MasterOption {
  id: number;
  name: string;
}

export interface ProjectCreatePayload {
  district_work_id: number;
  main_category_id: number;
  district_id: number;
  project_name: string;
  ta_amount: number;
  work_name_id?: number;
  assembly_segment_id?: number;
  block_id?: number;
  village_panchayat?: string;
  locality?: string;
  gps_address?: string;
  latitude?: string;
  longitude?: string;
}

@Injectable({
  providedIn: 'root',
})
export class ProjectCreateService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = `${API_ORIGIN}/api/app/core-app-urls/gpms`;

  getDistrictWorks() {
    return this.http.get<{ district_works: MasterOption[] }>(`${this.apiUrl}/district-works/`);
  }

  getMainCategories() {
    return this.http.get<{ main_categories: MasterOption[] }>(`${this.apiUrl}/main-categories/`);
  }

  getDistricts() {
    return this.http.get<{ districts: MasterOption[] }>(`${this.apiUrl}/districts/`);
  }

  getAssemblySegments() {
    return this.http.get<{ assembly_segments: MasterOption[] }>(`${this.apiUrl}/assembly-segments/`);
  }

  getBlocks() {
    return this.http.get<{ blocks: MasterOption[] }>(`${this.apiUrl}/blocks/`);
  }

  getWorkNames() {
    return this.http.get<{ work_names: MasterOption[] }>(`${this.apiUrl}/work-names/`);
  }

  createProject(payload: ProjectCreatePayload) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/projects/create/`,
      payload,
      { withCredentials: true },
    );
  }
}
