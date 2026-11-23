import { NavItem } from '../../../shared/nav-item';

export const REPORT_EXTRACTS: { code: string; label: string }[] = [];

export const REPORTS_DATA_TABS = [
  { label: 'Projects', route: '/reports/register' },
] as const;

export const REPORTS_NAV_ITEMS: NavItem[] = [
  {
    label: 'Dashboard',
    route: '/reports',
    icon: 'dashboard',
    group: 'Register',
    module: 'dashboard',
    linkable: true,
    children: [
      {
        label: 'Scheme Wise Dashboard',
        route: '/reports/scheme-dashboard',
        icon: 'chart',
        module: 'dashboard',
      },
      {
        label: 'Amount Wise Dashboard',
        route: '/reports/amount-brackets',
        icon: 'chart',
        module: 'dashboard',
      },
<<<<<<< Updated upstream
      // TODO(extension-analytics): Under development, so hidden from the menu. The API
      // (extension-analytics/) is already deployed. Enable this item together with the
      // route in reports.routes.ts once the planned enhancements are done.
      // {
      //   label: 'Extension Analytics',
      //   route: '/reports/extension-analytics',
      //   icon: 'chart',
      //   module: 'dashboard',
      // },
=======
      {
        label: 'Extension Analytics',
        route: '/reports/extension-analytics',
        icon: 'chart',
        module: 'dashboard',
      },
>>>>>>> Stashed changes
    ],
  },
  {
    label: 'Data',
    route: '/reports/register',
    icon: 'list',
    group: 'Register',
    module: 'projects',
    children: [
      { label: 'Projects', route: '/reports/register', icon: 'list', module: 'projects' },
    ],
  },
  { label: 'Data Management', route: '/reports/ingest', icon: 'folder', group: 'Register', module: 'ingest' },
  {
    label: 'Interactive Excel Report',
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
    label: 'Interactive PPT Reports',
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
  // Personal to each login, so it sits outside the admin-only Configuration group.
  { label: 'Column order', route: '/reports/configuration/columns', icon: 'list', group: 'Report Templates' },
  {
    label: 'Configuration',
    route: '/reports/configuration',
    icon: 'settings',
    group: 'Configuration',
    children: [
      {
        label: 'Software configuration',
        route: '/reports/configuration/software',
        icon: 'settings',
        module: 'configuration',
      },
      // Admin + SU, like Access control ('access' = admin-level in hasModule).
      {
        label: 'Template Version Tracking',
        route: '/reports/configuration/template-activity',
        icon: 'chart',
        module: 'access',
      },
      { label: 'Access control', route: '/reports/configuration/access', icon: 'team', module: 'access' },
      {
        label: 'Report Downloads',
        route: '/reports/configuration/report-downloads',
        icon: 'chart',
        module: 'configuration',
      },
    ],
  },
  { label: 'Workspaces', route: '/', icon: 'play', group: 'Other systems' },
];
