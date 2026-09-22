import { NavItem } from '../../../shared/nav-item';

export const REPORT_EXTRACTS: { code: string; label: string }[] = [];

export const REPORTS_DATA_TABS = [
  { label: 'Projects', route: '/reports/register' },
  { label: 'Progress', route: '/reports/progress' },
  { label: 'Financial', route: '/reports/financial' },
] as const;

export const REPORTS_NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', route: '/reports', icon: 'dashboard', group: 'Register', module: 'dashboard' },
  {
    label: 'Data',
    route: '/reports/register',
    icon: 'list',
    group: 'Register',
    module: 'projects',
    children: [
      { label: 'Projects', route: '/reports/register', icon: 'list', module: 'projects' },
      { label: 'Progress', route: '/reports/progress', icon: 'chart', module: 'progress' },
      { label: 'Financial', route: '/reports/financial', icon: 'receipt', module: 'financial' },
    ],
  },
  { label: 'Data Management', route: '/reports/ingest', icon: 'folder', group: 'Register', module: 'ingest' },
  {
    label: 'Interactive Report',
    route: '/reports/interactive',
    icon: 'chart',
    group: 'Report Templates',
    module: 'interactive',
  },
  {
    label: 'Abstract Summary',
    route: '/reports/abstract',
    icon: 'chart',
    group: 'Report Templates',
    module: 'abstract',
  },
  {
    label: 'Presentations',
    route: '/reports/presentations',
    icon: 'chart',
    group: 'Report Templates',
    module: 'presentations',
  },
  // {
  //   label: 'Reporting superset',
  //   route: '/reports/superset',
  //   icon: 'list',
  //   group: 'Report Templates',
  // },
  ...REPORT_EXTRACTS.map((report) => ({
    label: report.label,
    route: `/reports/generate/${report.code}`,
    icon: 'chart',
    group: 'Report Templates',
  })),
  {
    label: 'Configuration',
    route: '/reports/configuration',
    icon: 'settings',
    group: 'Configuration',
    children: [
      { label: 'Column order', route: '/reports/configuration/columns', icon: 'list', module: 'configuration' },
      {
        label: 'Software configuration',
        route: '/reports/configuration/software',
        icon: 'settings',
        module: 'configuration',
      },
      { label: 'Access control', route: '/reports/configuration/access', icon: 'team', module: 'access' },
    ],
  },
  { label: 'Workspaces', route: '/', icon: 'play', group: 'Other systems' },
];
