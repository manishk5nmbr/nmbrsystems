import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  AgencyStatusEventRow,
  AgencyType,
  ConsultantType,
  NameRow,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { dateInputValue, displayReportDateTime } from '../../reports-services/reports-date';

const KINDS = [
  'districts',
  'constituencies',
  'subdivisions',
  'blocks',
  'panchayats',
  'schemes',
  'agencies',
  'consultants',
  'countries',
  'facilities',
] as const;

export const AGENCY_STATUSES = [
  { value: 'ACTIVE', label: 'Active' },
  { value: 'DEBARRED', label: 'De-barred' },
  { value: 'BLACKLISTED', label: 'Blacklisted' },
] as const;

const DEFAULT_AGENCY_STATE = 'Bihar';
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PIN_RE = /^[1-9][0-9]{5}$/;
const PAN_RE = /^[A-Z]{5}[0-9]{4}[A-Z]$/;
const GST_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
const CIN_RE = /^[UL][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$/;
const AADHAAR_RE = /^[2-9][0-9]{11}$/;
const UNIQUE_AGENCY_FIELDS = [
  { key: 'registration_number', label: 'Registration number' },
  { key: 'cin_no', label: 'CIN' },
  { key: 'pan_no', label: 'PAN' },
  { key: 'gst_no', label: 'GST' },
  { key: 'aadhar_no', label: 'Aadhaar' },
] as const;
type NameKind = (typeof KINDS)[number];

const COPY: Record<NameKind, { title: string; subtitle: string; noun: string; add: string }> = {
  districts: {
    title: 'Districts',
    subtitle: 'Fixed district list. Projects map here — rename and every linked row follows.',
    noun: 'district',
    add: 'Add district',
  },
  constituencies: {
    title: 'Vidhan Sabha',
    subtitle:
      'Assembly segments belong to a district. Compared with the official Vidhan Sabha list — imported names stay, mismatches are shown as suggestions.',
    noun: 'Vidhan Sabha',
    add: 'Add Vidhan Sabha',
  },
  subdivisions: {
    title: 'Sub Divisions',
    subtitle:
      'Sub divisions belong to a district. Created from import or added here, then used on every project row.',
    noun: 'sub division',
    add: 'Add sub division',
  },
  blocks: {
    title: 'Blocks',
    subtitle:
      'Blocks belong to a district. Compared with the official block list — imported names stay, mismatches are shown as suggestions.',
    noun: 'block',
    add: 'Add block',
  },
  panchayats: {
    title: 'Panchayats',
    subtitle:
      'Panchayats belong to a district. Created from import or added here, then used on every project row.',
    noun: 'panchayat',
    add: 'Add panchayat',
  },
  schemes: {
    title: 'Schemes',
    subtitle: 'Source of fund. Import and cell edits match the code or this name.',
    noun: 'scheme',
    add: 'Add scheme',
  },
  agencies: {
    title: 'Agencies',
    subtitle:
      'Contractor register. Use Update Status to change Active / De-barred / Blacklisted; the status log keeps each change.',
    noun: 'agency',
    add: 'Add agency',
  },
  consultants: {
    title: 'Consultant Master',
    subtitle:
      'Consultant register used for design and supervision. Add, edit, or remove consultants here.',
    noun: 'consultant',
    add: 'Add consultant',
  },
  countries: {
    title: 'Countries',
    subtitle:
      'Country master used by agencies. Only India is active; turn others on if a vendor is registered there.',
    noun: 'country',
    add: 'Add country',
  },
  facilities: {
    title: 'Facility types',
    subtitle: 'Health facility classes used to group projects on report extracts.',
    noun: 'facility type',
    add: 'Add facility type',
  },
};

const TABS: { kind: NameKind; label: string }[] = [
  { kind: 'districts', label: 'Districts' },
  { kind: 'constituencies', label: 'Vidhan Sabha' },
  { kind: 'subdivisions', label: 'Sub Divisions' },
  { kind: 'blocks', label: 'Blocks' },
  { kind: 'panchayats', label: 'Panchayats' },
  { kind: 'schemes', label: 'Schemes' },
  { kind: 'agencies', label: 'Agencies' },
  { kind: 'consultants', label: 'Consultant Master' },
  { kind: 'countries', label: 'Countries' },
  { kind: 'facilities', label: 'Facility types' },
];

@Component({
  selector: 'app-reports-names',
  imports: [FormsModule, Btn, Spinner, RouterLink, UploadHint],
  templateUrl: './reports-names.component.html',
  styleUrl: './reports-names.component.scss',
})
export class ReportsNamesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);
  protected readonly fileLimits = inject(FileLimitsService);
  protected readonly files = inject(ProtectedFileService);

  protected readonly tabs = TABS;
  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly canManageConsultants = signal(false);
  protected readonly kind = signal<NameKind>('districts');
  protected readonly items = signal<NameRow[]>([]);
  protected readonly districts = signal<NameRow[]>([]);
  protected readonly countries = signal<NameRow[]>([]);
  protected readonly agencyTypes = signal<AgencyType[]>([]);
  private allAgencyTypes: AgencyType[] = [];
  protected readonly consultantTypes = signal<ConsultantType[]>([]);
  private allConsultantTypes: ConsultantType[] = [];
  protected readonly statusEvents = signal<AgencyStatusEventRow[]>([]);
  protected readonly statusFilter = signal('');
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly editorOpen = signal(false);
  protected readonly statusEditorOpen = signal(false);
  protected readonly statusError = signal('');
  protected readonly editing = signal<NameRow | null>(null);
  protected readonly q = signal('');
  protected readonly districtFilter = signal('');
  protected readonly officialFilter = signal<'all' | 'anomaly'>('all');
  protected readonly projectDir = signal<'asc' | 'desc' | ''>('');
  protected draftName = '';
  protected draftCode = '';
  protected draftDivision = '';
  protected draftRegion = '';
  protected draftReportCode = '';
  protected draftDistrictId: number | '' = '';
  protected draftClass = '';
  protected draftRegistrationNumber = '';
  protected draftCompanyTypeId: number | '' = '';
  protected draftConsultantTypeId: number | '' = '';
  protected draftSerialNumber: number | null = null;
  protected draftContact1 = '';
  protected draftContact2 = '';
  protected draftEmail = '';
  protected draftAddress = '';
  protected agencyErrors: Record<string, string> = {};
  protected draftCity = '';
  protected draftState = '';
  protected draftPinCode = '';
  protected draftCountryId: number | '' = '';
  protected draftCin = '';
  protected draftPan = '';
  protected draftGst = '';
  protected draftAadhar = '';
  protected draftRegFrom = '';
  protected draftRegTo = '';
  protected draftStatus = 'ACTIVE';
  protected draftStatusFrom = '';
  protected draftStatusTo = '';
  protected draftOrderNo = '';
  protected draftOrderDate = '';
  protected draftOrderFile: File | null = null;
  protected draftRemarks = '';
  protected draftActive = true;
  protected deleteConfirmOpen = false;
  protected deleteConfirmText = '';
  protected bulkDeleteOpen = false;
  protected bulkDeleteText = '';

  protected readonly copy = computed(() => COPY[this.kind()]);
  protected readonly statuses = AGENCY_STATUSES;
  protected readonly isAgency = computed(() => this.kind() === 'agencies');
  protected readonly isConsultant = computed(() => this.kind() === 'consultants');
  protected readonly isCountry = computed(() => this.kind() === 'countries');
  protected readonly needsDistrict = computed(() => {
    const kind = this.kind();
    return (
      kind === 'blocks' ||
      kind === 'constituencies' ||
      kind === 'subdivisions' ||
      kind === 'panchayats'
    );
  });
  protected readonly hasOfficial = computed(() => {
    const kind = this.kind();
    return kind === 'blocks' || kind === 'constituencies';
  });
  protected readonly unusedRows = computed(() => {
    if (this.kind() === 'consultants') {
      return [];
    }
    const district = this.districtFilter();
    return this.items().filter((row) => {
      if (row.projects || 0) {
        return false;
      }
      if (row.seeded) {
        return false;
      }
      if (district && String(row.district_id || '') !== district) {
        return false;
      }
      return true;
    });
  });
  protected readonly unusedCount = computed(() => this.unusedRows().length);
  protected readonly anomalyCount = computed(
    () => this.items().filter((row) => row.official && !row.official.ok).length,
  );
  protected readonly filtered = computed(() => {
    const search = this.q().trim().toLowerCase();
    const district = this.districtFilter();
    const rows = this.items().filter((row) => {
      if (district && String(row.district_id || '') !== district) {
        return false;
      }
      if (this.officialFilter() === 'anomaly' && !(row.official && !row.official.ok)) {
        return false;
      }
      if (this.statusFilter() && (row.current_status || '') !== this.statusFilter()) {
        return false;
      }
      if (!search) {
        return true;
      }
      return [
        row.name,
        row.code,
        row.division,
        row.region,
        row.report_code,
        row.district,
        row.registration_number,
        row.company_type,
        row.consultant_type,
        row.email_id,
        row.city,
        row.country,
        row.current_status_label,
      ]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(search));
    });
    const dir = this.projectDir();
    if (!dir) {
      return rows;
    }
    return [...rows].sort((a, b) => {
      const diff = (a.projects || 0) - (b.projects || 0);
      if (diff) {
        return dir === 'asc' ? diff : -diff;
      }
      return (a.name || '').localeCompare(b.name || '');
    });
  });

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      const kind = params.get('kind') || '';
      if (!KINDS.includes(kind as NameKind)) {
        void this.router.navigate(['/reports/ingest/fields/districts']);
        return;
      }
      this.kind.set(kind as NameKind);
      this.canManageConsultants.set(false);
      this.q.set('');
      this.districtFilter.set('');
      this.officialFilter.set('all');
      this.statusFilter.set('');
      this.projectDir.set('');
      this.closeEditor();
      this.closeStatusEditor();
      this.resetBulkDelete();
      this.load();
    });
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.nameRows(this.kind()).subscribe({
      next: (res) => {
        this.loading.set(false);
        this.items.set(res.items);
        this.canManageConsultants.set(
          this.kind() === 'consultants' && res.can_manage === true,
        );
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load master fields.');
      },
    });
    if (this.needsDistrict() || this.kind() === 'districts') {
      this.api.nameRows('districts').subscribe({
        next: (res) => this.districts.set(res.items),
      });
    }
    if (this.isAgency()) {
      this.api.nameRows('countries').subscribe({
        next: (res) =>
          this.countries.set((res.items || []).filter((item) => item.is_active !== false)),
      });
      this.api.agencyTypes().subscribe({
        next: (res) => {
          this.allAgencyTypes = res.items || [];
          this.refreshAgencyTypeOptions();
        },
        error: () => {
          this.allAgencyTypes = [];
          this.agencyTypes.set([]);
        },
      });
    }
    if (this.isConsultant()) {
      this.api.nameRows('countries').subscribe({
        next: (res) =>
          this.countries.set((res.items || []).filter((item) => item.is_active !== false)),
      });
      this.api.consultantTypes().subscribe({
        next: (res) => {
          this.allConsultantTypes = res.items || [];
          this.refreshConsultantTypeOptions();
        },
        error: () => {
          this.allConsultantTypes = [];
          this.consultantTypes.set([]);
        },
      });
    }
  }

  protected toggleProjectSort(): void {
    const current = this.projectDir();
    this.projectDir.set(current === 'desc' ? 'asc' : current === 'asc' ? '' : 'desc');
  }

  protected canDelete(): boolean {
    const row = this.editing();
    return Boolean(this.isAdmin && row && !(row.projects || 0) && !row.seeded);
  }

  protected canManageCurrentMaster(): boolean {
    return this.isAdmin || (this.isConsultant() && this.canManageConsultants());
  }

  protected openCreate(): void {
    if (!this.canManageCurrentMaster()) {
      return;
    }
    this.resetBulkDelete();
    this.closeStatusEditor();
    this.editing.set(null);
    this.draftName = '';
    this.draftCode = '';
    this.draftDivision = '';
    this.draftRegion = '';
    this.draftReportCode = '';
    this.draftClass = '';
    this.draftDistrictId = this.districtFilter() ? Number(this.districtFilter()) : '';
    this.resetAgencyDraft();
    this.resetConsultantDraft();
    this.resetCountryDraft();
    this.error.set('');
    this.resetDeleteConfirm();
    this.editorOpen.set(true);
  }

  protected openEdit(row: NameRow): void {
    if (!this.canManageCurrentMaster()) {
      return;
    }
    this.closeStatusEditor();
    this.editing.set(row);
    this.draftName = row.name;
    this.draftCode = row.code || '';
    this.draftDivision = row.division || '';
    this.draftRegion = row.region || '';
    this.draftReportCode = row.report_code || '';
    this.draftClass = row.major_project_class || '';
    this.draftDistrictId = row.district_id || '';
    this.hydrateAgencyDraft(row);
    this.hydrateConsultantDraft(row);
    this.hydrateCountryDraft(row);
    this.error.set('');
    this.resetDeleteConfirm();
    this.editorOpen.set(true);
  }

  protected openStatusEditor(row: NameRow): void {
    if (!this.isAdmin || !this.isAgency()) {
      return;
    }
    this.editorOpen.set(false);
    this.resetDeleteConfirm();
    this.editing.set(row);
    this.hydrateAgencyDraft(row);
    this.statusError.set('');
    this.statusEditorOpen.set(true);
    this.api.agencyStatusEvents(row.id).subscribe({
      next: (res) => this.statusEvents.set(res.events || []),
      error: () => this.statusEvents.set([]),
    });
  }

  protected closeEditor(): void {
    if (this.saving()) {
      return;
    }
    this.editorOpen.set(false);
    if (!this.statusEditorOpen()) {
      this.editing.set(null);
    }
    this.resetDeleteConfirm();
  }

  protected closeStatusEditor(): void {
    if (this.saving()) {
      return;
    }
    this.statusEditorOpen.set(false);
    this.statusError.set('');
    if (!this.editorOpen()) {
      this.editing.set(null);
    }
  }

  protected openDelete(): void {
    if (!this.canDelete() || this.saving()) {
      return;
    }
    this.deleteConfirmOpen = true;
    this.deleteConfirmText = '';
    this.error.set('');
  }

  protected cancelDelete(): void {
    if (this.saving()) {
      return;
    }
    this.resetDeleteConfirm();
  }

  private resetDeleteConfirm(): void {
    this.deleteConfirmOpen = false;
    this.deleteConfirmText = '';
  }

  protected deleteItem(): void {
    const row = this.editing();
    if (!row || !this.canDelete() || this.saving()) {
      return;
    }
    if (this.deleteConfirmText.trim().toUpperCase() !== 'DELETE') {
      this.error.set('Type DELETE to confirm');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.api.deleteName(this.kind(), row.id).subscribe({
      next: () => {
        this.saving.set(false);
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        if (this.kind() === 'districts') {
          this.districts.update((rows) => rows.filter((item) => item.id !== row.id));
        }
        this.editorOpen.set(false);
        this.editing.set(null);
        this.resetDeleteConfirm();
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not delete.');
      },
    });
  }

  protected openBulkDelete(): void {
    if (!this.isAdmin || this.saving() || !this.unusedCount()) {
      return;
    }
    this.closeEditor();
    this.bulkDeleteOpen = true;
    this.bulkDeleteText = '';
    this.error.set('');
  }

  protected cancelBulkDelete(): void {
    if (this.saving()) {
      return;
    }
    this.resetBulkDelete();
    this.error.set('');
  }

  private resetBulkDelete(): void {
    this.bulkDeleteOpen = false;
    this.bulkDeleteText = '';
  }

  protected deleteUnused(): void {
    if (!this.isAdmin || this.saving() || !this.unusedCount()) {
      return;
    }
    if (this.bulkDeleteText.trim().toUpperCase() !== 'DELETE') {
      this.error.set('Type DELETE to confirm');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    const districtId =
      this.needsDistrict() && this.districtFilter() ? Number(this.districtFilter()) : null;
    this.api
      .deleteUnusedNames(this.kind(), {
        confirm: 'DELETE',
        ...(districtId ? { district_id: districtId } : {}),
      })
      .subscribe({
        next: (res) => {
          this.saving.set(false);
          const removed = new Set(res.ids || []);
          this.items.update((rows) => rows.filter((item) => !removed.has(item.id)));
          if (this.kind() === 'districts') {
            this.districts.update((rows) => rows.filter((item) => !removed.has(item.id)));
          }
          this.resetBulkDelete();
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not delete unused records.');
        },
      });
  }

  protected save(): void {
    if (!this.canManageCurrentMaster() || this.saving()) {
      return;
    }
    const name = this.draftName.trim();
    if (!name) {
      this.error.set('Name is required');
      return;
    }
    if (this.kind() === 'countries' && !this.draftCode.trim()) {
      this.error.set('Country code is required');
      return;
    }
    const payload: Record<string, string | number | null> = { name };
    const kind = this.kind();
    if (kind === 'districts') {
      payload['division'] = this.draftDivision.trim();
      payload['region'] = this.draftRegion.trim();
    }
    if (kind === 'schemes') {
      payload['code'] = this.draftCode.trim();
      payload['report_code'] = this.draftReportCode.trim();
    }
    if (kind === 'facilities') {
      payload['code'] = this.draftCode.trim();
      payload['major_project_class'] = this.draftClass.trim();
    }
    if (kind === 'countries') {
      payload['code'] = this.draftCode.trim().toUpperCase();
      payload['is_active'] = this.draftActive ? 'true' : 'false';
    }
    if (kind === 'agencies') {
      const fieldErrors = this.validateAgencyDraft();
      this.agencyErrors = fieldErrors;
      const firstError = Object.values(fieldErrors)[0];
      if (firstError) {
        this.error.set(firstError);
        return;
      }
      Object.assign(payload, this.agencyPayload());
    }
    if (kind === 'consultants') {
      if (!this.draftConsultantTypeId) {
        this.error.set('Choose a consultant type');
        return;
      }
      if (
        this.isDesignConsultantDraft() &&
        (!Number.isInteger(Number(this.draftSerialNumber)) ||
          Number(this.draftSerialNumber) < 1)
      ) {
        this.error.set('Enter a positive serial number for the Design Consultant');
        return;
      }
      const fieldErrors = this.validateConsultantDraft();
      this.agencyErrors = fieldErrors;
      const firstError = Object.values(fieldErrors)[0];
      if (firstError) {
        this.error.set(firstError);
        return;
      }
      Object.assign(payload, this.consultantPayload());
    }
    if (this.needsDistrict()) {
      if (!this.draftDistrictId) {
        this.error.set('Choose a district');
        return;
      }
      payload['district_id'] = Number(this.draftDistrictId);
    }
    this.saving.set(true);
    this.error.set('');
    const row = this.editing();
    const request = row
      ? this.api.updateName(kind, row.id, payload)
      : this.api.saveName(kind, payload);
    request.subscribe({
      next: (res) => {
        this.saving.set(false);
        this.items.update((rows) => {
          if (row) {
            return rows.map((item) => (item.id === row.id ? res.item : item));
          }
          return [...rows, res.item];
        });
        if (kind === 'districts' && !row) {
          this.districts.update((rows) => [...rows, res.item]);
        }
        if (kind === 'countries') {
          this.countries.update((rows) => {
            if (row) {
              return rows.map((item) => (item.id === row.id ? res.item : item));
            }
            return res.item.is_active === false ? rows : [...rows, res.item];
          });
        }
        this.statusEvents.set(res.item.status_events || []);
        this.editorOpen.set(false);
        this.editing.set(null);
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not save.');
      },
    });
  }

  protected isActiveStatus(): boolean {
    return this.draftStatus === 'ACTIVE';
  }

  protected onStatusChange(): void {
    if (this.draftStatus === 'ACTIVE') {
      this.draftStatusFrom = this.draftRegFrom;
      this.draftStatusTo = this.draftRegTo;
    }
  }

  protected onRegistrationDatesChange(): void {
    if (this.draftStatus === 'ACTIVE') {
      this.draftStatusFrom = this.draftRegFrom;
      this.draftStatusTo = this.draftRegTo;
    }
  }

  protected statusChanged(): boolean {
    const current = this.editing()?.current_status || '';
    if (!this.editing()) {
      return this.draftStatus !== 'ACTIVE';
    }
    return this.draftStatus !== current;
  }

  protected addStatusHistory(): void {
    const row = this.editing();
    if (!this.isAdmin || !row || this.saving() || !this.statusChanged()) {
      this.statusError.set('Choose a different status to update.');
      return;
    }
    if (this.draftOrderFile && !this.draftOrderFile.name.toLowerCase().endsWith('.pdf')) {
      this.statusError.set('Order file must be a PDF');
      return;
    }
    this.saving.set(true);
    this.statusError.set('');
    const statusFrom = this.draftStatus === 'ACTIVE' ? this.draftRegFrom : this.draftStatusFrom;
    const statusTo = this.draftStatus === 'ACTIVE' ? this.draftRegTo : this.draftStatusTo;
    this.api
      .addAgencyStatusEvent(
        row.id,
        {
          to_status: this.draftStatus,
          status_effected_from: statusFrom || '',
          status_effected_to: statusTo || '',
          order_no: this.draftOrderNo.trim(),
          order_date: this.draftOrderDate || '',
          remarks: this.draftRemarks.trim(),
        },
        this.draftOrderFile,
      )
      .subscribe({
        next: (res) => {
          this.saving.set(false);
          this.statusEvents.set(res.events || []);
          if (res.item) {
            this.editing.set(res.item);
            this.items.update((rows) =>
              rows.map((item) => (item.id === res.item?.id ? res.item : item)),
            );
            this.hydrateAgencyDraft(res.item);
          }
        },
        error: (err) => {
          this.saving.set(false);
          this.statusError.set(err?.error?.error || 'Could not update status.');
        },
      });
  }

  protected formatWhen(value: string | null | undefined): string {
    return displayReportDateTime(value);
  }

  protected clearAgencyError(key: string): void {
    if (!this.agencyErrors[key]) {
      return;
    }
    const next = { ...this.agencyErrors };
    delete next[key];
    this.agencyErrors = next;
  }

  protected onPinInput(value: string): void {
    this.draftPinCode = value.replace(/\D/g, '').slice(0, 6);
    this.clearAgencyError('pin_code');
  }

  protected onOrderFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] || null;
    if (file && !file.name.toLowerCase().endsWith('.pdf')) {
      this.statusError.set('Order file must be a PDF');
      this.draftOrderFile = null;
      input.value = '';
      return;
    }
    const tooLarge = this.fileLimits.errorFor(file, 'document');
    if (tooLarge) {
      this.statusError.set(tooLarge);
      this.draftOrderFile = null;
      input.value = '';
      return;
    }
    this.statusError.set('');
    this.draftOrderFile = file;
  }

  private resetAgencyDraft(): void {
    const india = this.countries().find((item) => item.code === 'IN');
    this.draftRegistrationNumber = '';
    this.draftCompanyTypeId = '';
    this.draftContact1 = '';
    this.draftContact2 = '';
    this.draftEmail = '';
    this.draftAddress = '';
    this.draftCity = '';
    this.draftState = DEFAULT_AGENCY_STATE;
    this.draftPinCode = '';
    this.draftCountryId = india?.id ?? '';
    this.draftCin = '';
    this.draftPan = '';
    this.draftGst = '';
    this.draftAadhar = '';
    this.draftRegFrom = '';
    this.draftRegTo = '';
    this.draftStatus = 'ACTIVE';
    this.draftStatusFrom = '';
    this.draftStatusTo = '';
    this.draftOrderNo = '';
    this.draftOrderDate = '';
    this.draftOrderFile = null;
    this.draftRemarks = '';
    this.agencyErrors = {};
    this.statusEvents.set([]);
    this.refreshAgencyTypeOptions();
  }

  private resetCountryDraft(): void {
    this.draftActive = true;
  }

  private hydrateAgencyDraft(row: NameRow): void {
    this.draftRegistrationNumber = row.registration_number || '';
    this.draftCompanyTypeId = row.company_type_id || '';
    this.draftContact1 = row.contact_no1 || '';
    this.draftContact2 = row.contact_no2 || '';
    this.draftEmail = row.email_id || '';
    this.draftAddress = row.address || '';
    this.draftCity = row.city || '';
    this.draftState = row.state || DEFAULT_AGENCY_STATE;
    this.draftPinCode = row.pin_code || '';
    this.draftCountryId = row.country_id || '';
    this.draftCin = row.cin_no || '';
    this.draftPan = row.pan_no || '';
    this.draftGst = row.gst_no || '';
    this.draftAadhar = row.aadhar_no || '';
    this.agencyErrors = {};
    this.draftRegFrom = dateInputValue(row.registration_valid_from);
    this.draftRegTo = dateInputValue(row.registration_valid_to);
    this.draftStatus = row.current_status || 'ACTIVE';
    this.draftStatusFrom = dateInputValue(row.status_effected_from);
    this.draftStatusTo = dateInputValue(row.status_effected_to);
    this.draftOrderNo = '';
    this.draftOrderDate = '';
    this.draftOrderFile = null;
    this.draftRemarks = '';
    this.statusEvents.set(row.status_events || []);
    this.refreshAgencyTypeOptions();
  }

  private refreshAgencyTypeOptions(): void {
    const currentId = this.draftCompanyTypeId;
    this.agencyTypes.set(
      this.allAgencyTypes.filter((item) => item.is_active !== false || item.id === currentId),
    );
  }

  private refreshConsultantTypeOptions(): void {
    const currentId = this.draftConsultantTypeId;
    this.consultantTypes.set(
      this.allConsultantTypes.filter((item) => item.is_active !== false || item.id === currentId),
    );
  }

  protected isDesignConsultantDraft(): boolean {
    const selectedId = Number(this.draftConsultantTypeId);
    return this.consultantTypes().some(
      (type) =>
        type.id === selectedId &&
        type.name.trim().toLowerCase() === 'design consultant',
    );
  }

  private resetConsultantDraft(): void {
    const india = this.countries().find((item) => item.code === 'IN');
    this.draftConsultantTypeId = '';
    this.draftSerialNumber = null;
    this.draftContact1 = '';
    this.draftContact2 = '';
    this.draftCity = '';
    this.draftState = DEFAULT_AGENCY_STATE;
    this.draftPinCode = '';
    this.draftCountryId = india?.id ?? '';
    this.draftCin = '';
    this.draftPan = '';
    this.draftGst = '';
    this.draftAadhar = '';
    this.draftActive = true;
    this.agencyErrors = {};
    this.refreshConsultantTypeOptions();
  }

  private hydrateConsultantDraft(row: NameRow): void {
    this.draftConsultantTypeId = row.consultant_type_id || '';
    this.draftSerialNumber = row.serial_number ?? null;
    this.draftContact1 = row.contact_no1 || '';
    this.draftContact2 = row.contact_no2 || '';
    this.draftCity = row.city || '';
    this.draftState = row.state || DEFAULT_AGENCY_STATE;
    this.draftPinCode = row.pin_code || '';
    this.draftCountryId = row.country_id || '';
    this.draftCin = row.cin_no || '';
    this.draftPan = row.pan_no || '';
    this.draftGst = row.gst_no || '';
    this.draftAadhar = row.aadhar_no || '';
    this.draftActive = row.is_active !== false;
    this.refreshConsultantTypeOptions();
  }

  private consultantPayload(): Record<string, string | number | null> {
    return {
      consultant_type_id: this.draftConsultantTypeId ? Number(this.draftConsultantTypeId) : null,
      serial_number: this.isDesignConsultantDraft() ? this.draftSerialNumber : null,
      contact_no1: this.draftContact1.trim(),
      contact_no2: this.draftContact2.trim(),
      city: this.draftCity.trim(),
      state: this.draftState.trim(),
      pin_code: this.draftPinCode.trim(),
      country_id: this.draftCountryId ? Number(this.draftCountryId) : null,
      cin_no: this.draftCin.trim().toUpperCase(),
      pan_no: this.draftPan.trim().toUpperCase(),
      gst_no: this.draftGst.trim().toUpperCase(),
      aadhar_no: this.draftAadhar.replace(/\D/g, ''),
      is_active: this.draftActive ? 'true' : 'false',
    };
  }

  protected validateConsultantDraft(): Record<string, string> {
    const errors: Record<string, string> = {};
    const pin = this.draftPinCode.replace(/\D/g, '');
    if (pin && !PIN_RE.test(pin)) {
      errors['pin_code'] = 'PIN code must be 6 digits';
    }
    const cin = this.draftCin.replace(/\s+/g, '').toUpperCase();
    if (cin && !CIN_RE.test(cin)) {
      errors['cin_no'] = 'Enter a valid CIN';
    }
    const pan = this.draftPan.replace(/\s+/g, '').toUpperCase();
    if (pan && !PAN_RE.test(pan)) {
      errors['pan_no'] = 'Enter a valid PAN';
    }
    const gst = this.draftGst.replace(/\s+/g, '').toUpperCase();
    if (gst && !GST_RE.test(gst)) {
      errors['gst_no'] = 'Enter a valid GST number';
    }
    const aadhaar = this.draftAadhar.replace(/\D/g, '');
    if (aadhaar && !AADHAAR_RE.test(aadhaar)) {
      errors['aadhar_no'] = 'Enter a valid 12-digit Aadhaar number';
    }
    const values: Record<string, string> = {
      cin_no: cin,
      pan_no: pan,
      gst_no: gst,
      aadhar_no: aadhaar,
    };
    for (const field of UNIQUE_AGENCY_FIELDS) {
      if (field.key === 'registration_number') {
        continue;
      }
      const value = values[field.key];
      if (!value || errors[field.key]) {
        continue;
      }
      if (this.agencyValueTaken(field.key, value)) {
        errors[field.key] = `That ${field.label} is already in use`;
      }
    }
    return errors;
  }

  private hydrateCountryDraft(row: NameRow): void {
    this.draftActive = row.is_active !== false;
  }

  private agencyPayload(): Record<string, string | number | null> {
    return {
      registration_number: this.draftRegistrationNumber.trim(),
      company_type_id: this.draftCompanyTypeId ? Number(this.draftCompanyTypeId) : null,
      contact_no1: this.draftContact1.trim(),
      contact_no2: this.draftContact2.trim(),
      email_id: this.draftEmail.trim().toLowerCase(),
      address: this.draftAddress.trim(),
      city: this.draftCity.trim(),
      state: this.draftState.trim(),
      pin_code: this.draftPinCode.trim(),
      country_id: this.draftCountryId ? Number(this.draftCountryId) : null,
      cin_no: this.draftCin.trim().toUpperCase(),
      pan_no: this.draftPan.trim().toUpperCase(),
      gst_no: this.draftGst.trim().toUpperCase(),
      aadhar_no: this.draftAadhar.replace(/\D/g, ''),
      registration_valid_from: this.draftRegFrom || '',
      registration_valid_to: this.draftRegTo || '',
    };
  }

  protected validateAgencyDraft(): Record<string, string> {
    const errors: Record<string, string> = {};
    const email = this.draftEmail.trim();
    if (email && !EMAIL_RE.test(email)) {
      errors['email_id'] = 'Enter a valid email id';
    }
    const pin = this.draftPinCode.replace(/\D/g, '');
    if (pin && !PIN_RE.test(pin)) {
      errors['pin_code'] = 'PIN code must be 6 digits';
    }
    const cin = this.draftCin.replace(/\s+/g, '').toUpperCase();
    if (cin && !CIN_RE.test(cin)) {
      errors['cin_no'] = 'Enter a valid CIN';
    }
    const pan = this.draftPan.replace(/\s+/g, '').toUpperCase();
    if (pan && !PAN_RE.test(pan)) {
      errors['pan_no'] = 'Enter a valid PAN';
    }
    const gst = this.draftGst.replace(/\s+/g, '').toUpperCase();
    if (gst && !GST_RE.test(gst)) {
      errors['gst_no'] = 'Enter a valid GST number';
    }
    const aadhaar = this.draftAadhar.replace(/\D/g, '');
    if (aadhaar && !AADHAAR_RE.test(aadhaar)) {
      errors['aadhar_no'] = 'Enter a valid 12-digit Aadhaar number';
    }
    const values: Record<(typeof UNIQUE_AGENCY_FIELDS)[number]['key'], string> = {
      registration_number: this.draftRegistrationNumber.trim(),
      cin_no: cin,
      pan_no: pan,
      gst_no: gst,
      aadhar_no: aadhaar,
    };
    for (const field of UNIQUE_AGENCY_FIELDS) {
      const value = values[field.key];
      if (!value || errors[field.key]) {
        continue;
      }
      if (this.agencyValueTaken(field.key, value)) {
        errors[field.key] = `That ${field.label} is already in use`;
      }
    }
    return errors;
  }

  protected agencyValueTaken(
    field: (typeof UNIQUE_AGENCY_FIELDS)[number]['key'],
    value: string,
  ): boolean {
    const needle = value.trim().toLowerCase();
    const currentId = this.editing()?.id;
    return this.items().some((row) => {
      if (currentId && row.id === currentId) {
        return false;
      }
      return (
        String(row[field] || '')
          .trim()
          .toLowerCase() === needle
      );
    });
  }

  protected officialIssue(row: NameRow): string {
    const issue = row.official?.issue;
    if (issue === 'wrong_district') {
      return 'Other district';
    }
    if (issue === 'alias') {
      return 'Spelling';
    }
    if (issue === 'unknown') {
      return 'Not in list';
    }
    return 'Check';
  }

  protected officialSuggestion(row: NameRow): string {
    const match = row.official;
    if (!match) {
      return '—';
    }
    if (match.suggested && match.suggested_district) {
      return `${match.suggested} · ${match.suggested_district}`;
    }
    return match.suggested || '—';
  }
}
