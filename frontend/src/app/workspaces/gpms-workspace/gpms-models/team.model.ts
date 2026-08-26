export type TeamRole = 'ADMIN' | 'OPERATOR';

export interface TeamMember {
  id: number;
  username: string;
  email: string;
  full_name: string;
  first_name: string;
  last_name: string;
  role: TeamRole;
  is_active: boolean;
  date_joined: string | null;
}

export interface CreateTeamMemberRequest {
  username: string;
  email: string;
  password: string;
  full_name: string;
  role: TeamRole;
}

export const TEAM_ROLES: TeamRole[] = ['ADMIN', 'OPERATOR'];
