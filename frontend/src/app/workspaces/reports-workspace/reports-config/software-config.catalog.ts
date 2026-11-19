export interface SoftwareConfigItem {
  key: string;
  title: string;
  summary: string;
  route: string;
}

export interface SoftwareConfigSection {
  key: string;
  title: string;
  lead: string;
  items: SoftwareConfigItem[];
}

export const SOFTWARE_CONFIG_SECTIONS: SoftwareConfigSection[] = [
  {
    key: 'tender',
    title: 'Tender & agreement',
    lead: 'Settings used when entering Tender Details and agency master records.',
    items: [
      {
        key: 'agency-list',
        title: 'Agency list',
        summary: 'Which agency statuses appear in the Name of Agency dropdown.',
        route: '/reports/configuration/software/agency-list',
      },
      {
        key: 'agency-types',
        title: 'Agency type',
        summary: 'Active company types shown next to Registration number on the agency form.',
        route: '/reports/configuration/software/agency-types',
      },
      {
        key: 'consultant-types',
        title: 'Consultant type',
        summary: 'Active consultant types shown on the Consultant Master form.',
        route: '/reports/configuration/software/consultant-types',
      },
      {
        key: 'event-types',
        title: 'Event type',
        summary: 'Event types available in the Project Key Events module.',
        route: '/reports/configuration/software/event-types',
      },
      {
        key: 'fact-types',
        title: 'Fact type',
        summary: 'Fact types available in the Project Key Facts module.',
        route: '/reports/configuration/software/fact-types',
      },
      {
        key: 'units',
        title: 'Units',
        summary: 'Units available when entering Project Key Facts.',
        route: '/reports/configuration/software/units',
      },
      {
        key: 'issue-categories',
        title: 'Issue categories',
        summary: 'Categories available when recording Project Issues.',
        route: '/reports/configuration/software/issue-categories',
      },
      {
        key: 'file-limits',
        title: 'File uploads',
        summary: 'Maximum size for JPG photos and PDF documents. Allowed types are fixed.',
        route: '/reports/configuration/software/file-limits',
      },
      {
        key: 'presentation-logo',
        title: 'Presentation logo',
        summary: 'Default logo used on PowerPoint cover slides. Decks can still browse another logo or skip it.',
        route: '/reports/configuration/software/presentation-logo',
      },
    ],
  },
  {
    key: 'dashboards',
    title: 'Dashboards',
    lead: 'Settings used by the dashboards.',
    items: [
      {
        key: 'amount-brackets',
        title: 'Amount ranges',
        summary: 'Crore amounts that split projects into amount ranges on the Amount Wise Dashboard.',
        route: '/reports/configuration/software/amount-brackets',
      },
    ],
  },
  {
    key: 'progress',
    title: 'Progress',
    lead: 'Settings used when recording physical progress of work.',
    items: [
      {
        key: 'work-types',
        title: 'Work type',
        summary: 'Active work types shown when recording physical progress of work.',
        route: '/reports/configuration/software/work-types',
      },
    ],
  },
];
