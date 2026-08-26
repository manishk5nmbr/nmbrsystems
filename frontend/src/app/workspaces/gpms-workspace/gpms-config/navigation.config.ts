import { NavItem } from '../gpms-models/project.model';

export const GPMS_NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', route: '/dashboard', icon: 'dashboard', group: 'Main' },
  { label: 'Project Details List', route: '/projects', icon: 'list', group: 'Projects' },
  { label: 'PROJECT INFO List', route: '/projects/info', icon: 'info', group: 'Projects' },
  // { label: 'Project Start Details', route: '/projects/start', icon: 'play', group: 'Projects' },
  { label: 'Work Tracker', route: '/work-tracker', icon: 'tracker', group: 'Execution' },
  { label: 'Bills List', route: '/bills', icon: 'receipt', group: 'Execution' },
  { label: 'Field Reports', route: '/field-reports', icon: 'report', group: 'Execution' },
  { label: 'Hindrance Register', route: '/hindrances', icon: 'warning', group: 'Execution' },
  { label: 'Images Gallery', route: '/gallery', icon: 'image', group: 'Documents' },
  { label: 'Documents', route: '/documents', icon: 'folder', group: 'Documents' },
  { label: 'Milestone', route: '/milestones', icon: 'flag', group: 'Documents' },
  { label: 'FIT', route: '/fit', icon: 'chart', group: 'Documents' },
  { label: 'Manage Team', route: '/manage-team', icon: 'team', group: 'Administration' },
];

export const WORKFLOW_ACTIONS: Record<string, string> = {
  registered: 'UPLOAD BOQ',
  boq_uploaded: 'UPLOAD BOQ',
  boq_submitted: 'ADMINISTRATIVE APPROVAL DETAILS',
  admin_approval_submitted: 'GENERATE DPR DETAILS',
  dpr_submitted: 'GENERATE LOA DETAILS',
  loa_submitted: 'GENERATE AGREEMENT DETAILS',
  agreement_submitted: 'GENERATE TS DETAILS',
  ts_submitted: 'GENERATE WORK ORDER DETAILS',
  work_order_submitted: 'WORK START',
  ready_to_start: 'WORK START',
  in_progress: 'Work Tracker',
};
