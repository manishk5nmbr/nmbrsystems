export type TeamRole = 'ADMIN' | 'EDITOR' | 'READER';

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
  ADMIN: 'Admin',
  EDITOR: 'Engineer',
  READER: 'Reader',
};

export const ROLE_HELP: Record<TeamRole, string> = {
  ADMIN:
    'Can update project metadata, progression reports, financial reports, and financial forecasts. Can add or edit reports for any month.',
  EDITOR:
    'Can only add or edit progression reports, financial reports, and financial forecasts dated in the current month. Cannot change project metadata.',
  READER:
    'View only. Cannot add or edit project metadata, progression reports, financial reports, or financial forecasts.',
};
