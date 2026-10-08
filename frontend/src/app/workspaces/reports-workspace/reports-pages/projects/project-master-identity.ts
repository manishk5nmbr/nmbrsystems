import { ReportProject } from '../../reports-services/reports-api.service';
import { dateInputValue } from '../../reports-services/reports-date';

export const MASTER_IDENTITY_KEYS = [
  'district',
  'constituency',
  'subdivision',
  'block',
  'panchayat',
  'ward_no',
  'location',
  'gps_location',
  'latitude',
  'longitude',
  'fund',
  'facility_type',
  'project_group_name',
  'project_name',
  'description',
  'project_letter_num',
  'project_letter_date',
  'status',
] as const;

export const MASTER_MODULE_KEY = 'project-master';

export function emptyMasterDraft(): Record<string, string> {
  return Object.fromEntries(MASTER_IDENTITY_KEYS.map((key) => [key, '']));
}

export function draftFromProject(row: ReportProject | null): Record<string, string> {
  const draft = emptyMasterDraft();
  if (!row) {
    return draft;
  }
  const record = row as unknown as Record<string, unknown>;
  for (const key of MASTER_IDENTITY_KEYS) {
    const value = record[key];
    draft[key] =
      key === 'project_letter_date' ? dateInputValue(value) : value == null ? '' : String(value);
  }
  return draft;
}

export function payloadFromDraft(draft: Record<string, string>): Record<string, string> {
  const payload: Record<string, string> = {};
  for (const key of MASTER_IDENTITY_KEYS) {
    payload[key] = (draft[key] ?? '').trim();
  }
  return payload;
}
