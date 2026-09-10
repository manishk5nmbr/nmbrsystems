import { NavItem } from '../../../shared/nav-item';

export const REPORT_EXTRACTS: { code: string; label: string }[] = [
  // { code: 'R1', label: 'R1 · Major projects' },
  // { code: 'R2', label: 'R2 · PM-ABHIM' },
  // { code: 'R3', label: 'R3 · XV-FC' },
  // { code: 'R4', label: 'R4 · 7-Nishchay Yojna' },
  // { code: 'R5', label: 'R5 · NHM Project' },
  // { code: 'R6', label: 'R6 · Agriculture Department' },
  // { code: 'R7', label: 'R7 · Drug Warehouse' },
  // { code: 'R8', label: 'R8 · Drug Control Office' },
  // { code: 'R9', label: 'R9 · Conventional HWC' },
  // { code: 'R10', label: 'R10 · Health Dept Projects' },
  // { code: 'R11', label: 'R11 · SHS Projects' },
  // { code: 'R12', label: 'R12 · Vidhan Sabha (WIP/NS)' },
  // { code: 'R13', label: 'R13 · Ayush' },
];

export const REPORTS_DATA_TABS = [
  { label: 'Project', route: '/reports/districts' },
  { label: 'Progress', route: '/reports/progress' },
  { label: 'Financial', route: '/reports/financial' },
] as const;

export const REPORTS_NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', route: '/reports', icon: 'dashboard', group: 'Register' },
  {
    label: 'Data',
    route: '/reports/districts',
    icon: 'list',
    group: 'Register',
    children: [
      { label: 'Project', route: '/reports/districts', icon: 'list' },
      { label: 'Progress', route: '/reports/progress', icon: 'chart' },
      { label: 'Financial', route: '/reports/financial', icon: 'receipt' },
    ],
  },
  { label: 'Data Management', route: '/reports/ingest', icon: 'folder', group: 'Register' },
  {
    label: 'Interactive Report',
    route: '/reports/interactive',
    icon: 'chart',
    group: 'Report Templates',
  },
  {
    label: 'Abstract Summary',
    route: '/reports/abstract',
    icon: 'chart',
    group: 'Report Templates',
  },
  ...REPORT_EXTRACTS.map((report) => ({
    label: report.label,
    route: `/reports/generate/${report.code}`,
    icon: 'chart',
    group: 'Report Templates',
  })),
  { label: 'Workspaces', route: '/', icon: 'play', group: 'Other systems' },
];
