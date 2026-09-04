export type ProjectStatus =
  | 'registered'
  | 'boq_uploaded'
  | 'boq_submitted'
  | 'admin_approval_pending'
  | 'admin_approval_submitted'
  | 'dpr_pending'
  | 'dpr_submitted'
  | 'nit_recorded'
  | 'loa_pending'
  | 'loa_submitted'
  | 'agreement_pending'
  | 'agreement_submitted'
  | 'ts_pending'
  | 'ts_submitted'
  | 'work_order_pending'
  | 'work_order_submitted'
  | 'ready_to_start'
  | 'in_progress'
  | 'completed'
  | 'dropped';

export interface Project {
  id: number;
  projectCode: string;
  projectName: string;
  taAmount: number;
  boqAmount: number | null;
  currentStatus: ProjectStatus;
  createdAt: string;
  districtName: string;
  blockName?: string;
  locality?: string;
  physicalProgressPercent: number;
  financialProgressPercent: number;
  employer?: string;
  departmentName?: string;
  agreementAmount?: number | null;
}

export interface NavItem {
  label: string;
  route: string;
  icon: string;
  group?: string;
  children?: NavItem[];
}

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  registered: 'Registered',
  boq_uploaded: 'BOQ Uploaded',
  boq_submitted: 'BOQ Submitted',
  admin_approval_pending: 'Admin Approval Pending',
  admin_approval_submitted: 'Admin Approval Done',
  dpr_pending: 'DPR Pending',
  dpr_submitted: 'DPR Submitted',
  nit_recorded: 'NIT Recorded',
  loa_pending: 'LOA Pending',
  loa_submitted: 'LOA Submitted',
  agreement_pending: 'Agreement Pending',
  agreement_submitted: 'Agreement Done',
  ts_pending: 'TS Pending',
  ts_submitted: 'TS Submitted',
  work_order_pending: 'Work Order Pending',
  work_order_submitted: 'Work Order Done',
  ready_to_start: 'Ready to Start',
  in_progress: 'In Progress',
  completed: 'Completed',
  dropped: 'Dropped',
};

export const STATUS_VARIANT: Record<ProjectStatus, 'default' | 'info' | 'success' | 'warning' | 'danger'> = {
  registered: 'default',
  boq_uploaded: 'info',
  boq_submitted: 'info',
  admin_approval_pending: 'warning',
  admin_approval_submitted: 'info',
  dpr_pending: 'warning',
  dpr_submitted: 'info',
  nit_recorded: 'info',
  loa_pending: 'warning',
  loa_submitted: 'info',
  agreement_pending: 'warning',
  agreement_submitted: 'info',
  ts_pending: 'warning',
  ts_submitted: 'info',
  work_order_pending: 'warning',
  work_order_submitted: 'info',
  ready_to_start: 'info',
  in_progress: 'success',
  completed: 'success',
  dropped: 'danger',
};
