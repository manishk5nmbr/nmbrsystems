export type TeamRole = 'SU' | 'ADMIN' | 'EDITOR' | 'READER';

export interface AccessDistrict {
  id: number;
  name: string;
}

export interface UserAccessProfile {
  state_level: boolean;
  all_districts: boolean;
  districts: AccessDistrict[];
  assigned_district_ids?: number[];
  assigned_modules?: string[];
  modules: string[];
  can_view: boolean;
  can_add: boolean;
  can_edit: boolean;
  can_delete: boolean;
  edit_always: boolean;
  edit_days: number | null;
  delete_always: boolean;
  delete_days: number | null;
}

export interface AuthUser {
  id: number;
  username: string;
  email: string;
  full_name: string;
  first_name?: string;
  last_name?: string;
  role: TeamRole;
  can_access_gpms?: boolean;
  can_access_reports?: boolean;
  must_reset_password?: boolean;
  access?: UserAccessProfile;
}

export interface TeamMember {
  id: number;
  username: string;
  email: string;
  full_name: string;
  first_name: string;
  last_name: string;
  phone_number?: string;
  role: TeamRole;
  can_access_gpms: boolean;
  can_access_reports: boolean;
  is_active: boolean;
  must_reset_password?: boolean;
  date_joined: string | null;
  last_login?: string | null;
  access?: UserAccessProfile;
}

export interface CreateTeamMemberRequest {
  email: string;
  password?: string;
  full_name?: string;
  username?: string;
  role: TeamRole;
  can_access_gpms: boolean;
  can_access_reports: boolean;
}

export const TEAM_ROLES: TeamRole[] = ['ADMIN', 'EDITOR', 'READER'];

export const ROLE_LABELS: Record<TeamRole, string> = {
  SU: 'Super User',
  ADMIN: 'Admin',
  EDITOR: 'Engineer',
  READER: 'Reader',
};

export const ROLE_HELP: Record<TeamRole, string> = {
  SU: 'All Admin features, plus Configuration (column order for every report).',
  ADMIN:
    'Can update project metadata, progression reports, financial reports, and financial forecasts. Can add or edit reports for any month.',
  EDITOR:
    'Can only add or edit progression reports, financial reports, and financial forecasts dated in the current month. Cannot change project metadata.',
  READER:
    'View only. Cannot add or edit project metadata, progression reports, financial reports, or financial forecasts.',
};
