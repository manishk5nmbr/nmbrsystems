import { Injectable } from '@angular/core';
import { Project } from '../gpms-models/project.model';

@Injectable({ providedIn: 'root' })
export class ProjectMockService {
  private readonly projects: Project[] = [
    {
      id: 1,
      projectCode: 'MPL/1492/2023-27',
      projectName: 'CONSTRUCTION OF HWC',
      taAmount: 12500000,
      boqAmount: 11850000,
      currentStatus: 'in_progress',
      createdAt: '2024-03-15T10:30:00',
      districtName: 'PATNA',
      blockName: 'patna sadar',
      locality: 'Bakhtiyarpur Road',
      physicalProgressPercent: 62.5,
      financialProgressPercent: 58.3,
      employer: 'Data Entry',
      departmentName: 'Patna',
      agreementAmount: 11850000,
    },
    {
      id: 2,
      projectCode: 'WPU/1652/2023-27',
      projectName: 'ROAD WIDENING PHASE II',
      taAmount: 8750000,
      boqAmount: 8200000,
      currentStatus: 'dpr_pending',
      createdAt: '2024-02-20T14:15:00',
      districtName: 'PATNA',
      blockName: 'danapur',
      locality: 'Station Area',
      physicalProgressPercent: 0,
      financialProgressPercent: 0,
      employer: 'Engineer',
      departmentName: 'Patna',
      agreementAmount: undefined,
    },
    {
      id: 3,
      projectCode: 'MPL/1493/2023-27',
      projectName: 'COMMUNITY HALL RENOVATION',
      taAmount: 4500000,
      boqAmount: 4320000,
      currentStatus: 'registered',
      createdAt: '2024-04-01T09:00:00',
      districtName: 'PATNA',
      locality: 'Phulwari Sharif',
      physicalProgressPercent: 0,
      financialProgressPercent: 0,
      employer: 'Data Entry',
      departmentName: 'Patna',
    },
    {
      id: 4,
      projectCode: 'ULE/1031/2023-27',
      projectName: 'DRAINAGE IMPROVEMENT',
      taAmount: 6200000,
      boqAmount: 6050000,
      currentStatus: 'completed',
      createdAt: '2023-11-10T11:45:00',
      districtName: 'PATNA',
      blockName: 'patna sadar',
      physicalProgressPercent: 100,
      financialProgressPercent: 95.2,
      employer: 'Supervisor',
      departmentName: 'Patna',
      agreementAmount: 6050000,
    },
  ];

  getProjects(): Project[] {
    return [...this.projects];
  }

  getProject(id: number): Project | undefined {
    return this.projects.find((p) => p.id === id);
  }
}
