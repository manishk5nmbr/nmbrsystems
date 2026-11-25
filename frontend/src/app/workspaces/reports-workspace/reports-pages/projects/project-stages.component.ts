import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink, RouterLinkActive } from '@angular/router';
import { concatMap, forkJoin, from, map, of, switchMap, toArray } from 'rxjs';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { Btn } from '../../../../shared/components/btn/btn';
import {
  PhotoCapture,
  PhotoCaptureResult,
} from '../../../../shared/components/photo-capture/photo-capture';
import { openGoogleMapDialog } from '../../../../shared/components/photo-capture/photo-location';
import { PhotoSlideshow } from '../../../../shared/components/photo-capture/photo-slideshow';
import {
  newPhotoKey,
  photosFromRow,
  revokePhotoUrl,
  type SitePhoto,
} from '../../../../shared/components/photo-capture/site-photo';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { ProtectedSrcPipe } from '../../../../shared/components/protected-file/protected-src.pipe';
import { AsyncPipe } from '@angular/common';
import {
  LifecycleRecord,
  ProjectConsultantAllocation,
  ProjectLifecycleBundle,
  ReportProject,
  ReportsApiService,
  ConsultantOption,
  ConsultantTypeOption,
  EventTypeOption,
  WorkTypeOption,
  FactTypeOption,
  UnitOption,
  IssueCategoryOption,
  TenderAgencyOption,
} from '../../reports-services/reports-api.service';
import { dateInputValue, displayReportDate, isReportDateValue } from '../../reports-services/reports-date';
import {
  applyLifecycleReuse,
  clearLifecycleReuse,
  LIFECYCLE_REUSE,
  LifecycleReusePick,
  LifecycleReusePicker,
  reusedFileKeys,
} from './lifecycle-reuse-picker.component';
import {
  GROUPS,
  LifecycleField,
  LifecycleModuleDef,
  completionFromStartAndDuration,
  displayColumns,
  isFileColumn,
  projectionDifference,
  eventTakesPdf,
  isFieldVisible,
  validateLifecycleDraft,
  withAgencyRegistration,
} from './project-lifecycle.component';
import { ProjectMetadataFields } from './project-metadata-fields.component';
import { MASTER_MODULE_KEY, draftFromProject, payloadFromDraft } from './project-master-identity';

interface FieldHit {
  moduleKey: string;
  fieldKey: string;
  label: string;
  where: string;
}

/** Labels of the Project (identity) form, for the field search. */
const MASTER_FIELD_LABELS: [string, string][] = [
  ['district', 'District Name'],
  ['constituency', 'Vidhan Sabha'],
  ['subdivision', 'Subdivision'],
  ['block', 'Block'],
  ['panchayat', 'Panchayat'],
  ['ward_no', 'Ward'],
  ['location', 'Location'],
  ['gps_location', 'GPS Location'],
  ['latitude', 'Latitude'],
  ['longitude', 'Longitude'],
  ['fund', 'Source of Fund'],
  ['facility_type', 'Facility Type'],
  ['project_group_name', 'Project Group Name'],
  ['project_name', 'Name of Project'],
  ['description', 'Description'],
  ['project_letter_num', 'Project Letter No.'],
  ['project_letter_date', 'Project Letter Date'],
  ['status', 'Status'],
];

@Component({
  selector: 'app-project-stages',
  imports: [
    FormsModule,
    RouterLink,
    CommonModule,
    RouterLinkActive,
    Btn,
    Spinner,
    ProjectMetadataFields,
    PhotoCapture,
    PhotoSlideshow,
    UploadHint,
    ProtectedSrcPipe,
    AsyncPipe,
    LifecycleReusePicker,
  ],
  templateUrl: './project-stages.component.html',
  styleUrl: './project-stages.component.scss',
  host: {
    lang: 'en-IN',
  },
})
export class ProjectStagesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  protected readonly fileLimits = inject(FileLimitsService);
  protected readonly protectedFiles = inject(ProtectedFileService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  protected readonly groups = GROUPS;
  protected readonly isFileColumn = isFileColumn;
  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly exportingBlocks = signal(false);
  protected readonly allocationRows = signal<ProjectConsultantAllocation[]>([]);
  protected readonly allocationCanDecide = signal(false);
  protected readonly allocationLoading = signal(false);
  protected readonly allocationSavingId = signal<number | null>(null);
  protected readonly allocationError = signal('');
  protected readonly allocationNotice = signal('');
  protected readonly allocationReasons = signal<Record<number, string>>({});
  protected readonly project = signal<ReportProject | null>(null);
  protected readonly bundle = signal<ProjectLifecycleBundle | null>(null);
  protected readonly selectedKey = signal(
    this.router.url.includes('/register/') ? MASTER_MODULE_KEY : GROUPS[0]?.modules[0]?.key || '',
  );
  protected readonly editing = signal<LifecycleRecord | null>(null);
  protected readonly draft = signal<Record<string, string>>({});
  protected readonly masterDraft = signal<Record<string, string>>(draftFromProject(null));
  protected readonly files = signal<Record<string, File | null>>({});
  protected readonly cleared = signal<Record<string, boolean>>({});
  protected readonly confirmDelete = signal<LifecycleRecord | null>(null);
  protected readonly agencies = signal<TenderAgencyOption[]>([]);
  protected readonly sitePhotos = signal<SitePhoto[]>([]);
  protected readonly slideshow = signal<{ photos: SitePhoto[]; index: number } | null>(null);
  /** Every stage group starts expanded; the user can still fold any of them. */
  protected readonly openGroupKeys = signal<Set<string>>(
    new Set(GROUPS.map((group) => group.key)),
  );
  protected readonly fieldQuery = signal('');
  protected isEngineer = false;

  protected readonly fieldHits = computed<FieldHit[]>(() => {
    const query = this.fieldQuery().trim().toLowerCase();
    if (query.length < 2) {
      return [];
    }
    const matches = (text: string) => text.toLowerCase().includes(query);
    const hits: FieldHit[] = [];
    for (const [fieldKey, label] of MASTER_FIELD_LABELS) {
      if (matches(label)) {
        hits.push({ moduleKey: MASTER_MODULE_KEY, fieldKey, label, where: 'Project' });
      }
    }
    for (const group of GROUPS) {
      for (const module of group.modules) {
        if (matches(module.title)) {
          hits.push({ moduleKey: module.key, fieldKey: '', label: module.title, where: group.title });
        }
        for (const field of module.fields) {
          if (matches(field.label)) {
            hits.push({
              moduleKey: module.key,
              fieldKey: field.key,
              label: field.label,
              where: `${group.title} › ${module.title}`,
            });
          }
        }
      }
    }
    return hits.slice(0, 40);
  });

  protected readonly masterSelected = computed(() => this.selectedKey() === MASTER_MODULE_KEY);
  protected readonly selected = computed(() =>
    this.masterSelected() ? null : this.moduleByKey(this.selectedKey()),
  );
  protected readonly rows = computed(() => this.items(this.selected()));
  protected readonly formLocked = computed(() => {
    if (this.masterSelected()) {
      return !this.auth.canEditRecords();
    }
    if (this.selected()?.readonly) {
      return true;
    }
    const row = this.editing();
    if (row) {
      return row.can_edit === false;
    }
    return !this.canAdd();
  });

  // Return to the register with the filters/page the user left it with.
  protected readonly registerBase = this.returnUrl();
  protected readonly backLink = this.router.parseUrl(this.registerBase);

  private returnUrl(): string {
    const url = this.route.snapshot.queryParamMap.get('returnUrl') ?? '';
    // Only accept the register list itself, never an arbitrary URL.
    return /^\/reports\/register(\?|$)/.test(url) ? url : '/reports/register';
  }

  protected get backLabel(): string {
    return '← Projects';
  }

  ngOnInit(): void {
    this.isEngineer = this.auth.isEngineer();

    const id = Number(this.route.snapshot.paramMap.get('projectId'));
    if (!id) {
      this.router.navigateByUrl(this.registerBase);
      return;
    }
    this.load(id);
  }

  protected items(module: LifecycleModuleDef | null): LifecycleRecord[] {
    if (!module) {
      return [];
    }
    return this.bundle()?.modules?.[module.key]?.items || [];
  }

  protected canAdd(): boolean {
    return !!this.bundle()?.can_add && this.auth.canAdd();
  }

  protected hasAllocationReason(allocationId: number): boolean {
    return !!this.allocationReasons()[allocationId]?.trim();
  }

  protected setAllocationReason(allocationId: number, reason: string): void {
    this.allocationReasons.update((current) => ({ ...current, [allocationId]: reason }));
  }

  protected allocationDate(value: string | null): string {
    if (!value) {
      return '—';
    }
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  }

  protected decideAllocation(
    allocation: ProjectConsultantAllocation,
    decision: 'ACCEPTED' | 'DENIED',
  ): void {
    const projectId = this.project()?.id;
    if (!projectId || this.allocationSavingId()) {
      return;
    }
    const reason = this.allocationReasons()[allocation.id] || '';
    if (decision === 'DENIED' && !reason.trim()) {
      this.allocationError.set('Enter a reason before denying this allocation.');
      return;
    }
    this.allocationSavingId.set(allocation.id);
    this.allocationError.set('');
    this.allocationNotice.set('');
    this.api
      .decideProjectConsultantAllocation(
        projectId,
        allocation.id,
        decision,
        decision === 'DENIED' ? reason.trim() : '',
      )
      .subscribe({
        next: (response) => {
          this.allocationReasons.update((current) => {
            const next = { ...current };
            delete next[allocation.id];
            return next;
          });
          if (response.reassignment_error) {
            this.allocationError.set(response.reassignment_error);
          } else {
            this.allocationNotice.set(
              response.reassignment
                ? `Denied and reassigned to ${response.reassignment.consultant_name}.`
                : `Allocation ${decision.toLowerCase()}.`,
            );
          }
          this.loadAllocationRows(projectId);
        },
        error: (err) => {
          this.allocationSavingId.set(null);
          this.allocationError.set(
            err?.error?.error || 'Could not save the allocation decision.',
          );
        },
        complete: () => this.allocationSavingId.set(null),
      });
  }

  protected groupOpen(key: string): boolean {
    return this.openGroupKeys().has(key);
  }

  protected toggleGroup(key: string): void {
    this.openGroupKeys.update((current) => {
      const next = new Set(current);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }

  private ensureGroupOpen(key: string): void {
    if (key && !this.openGroupKeys().has(key)) {
      this.openGroupKeys.update((current) => new Set(current).add(key));
    }
  }

  protected jumpToField(hit: FieldHit): void {
    if (hit.moduleKey === MASTER_MODULE_KEY) {
      this.selectMaster();
    } else {
      const module = this.moduleByKey(hit.moduleKey);
      if (!module) {
        return;
      }
      this.select(module);
    }
    this.fieldQuery.set('');
    if (hit.fieldKey) {
      setTimeout(() => this.revealField(hit.fieldKey));
    }
  }

  private revealField(fieldKey: string): void {
    const panel = document.querySelector('.stages .panel');
    const target =
      panel?.querySelector<HTMLElement>(`[data-field="${fieldKey}"]`) ||
      panel?.querySelector<HTMLElement>(`[name="master-${fieldKey}"]`)?.closest<HTMLElement>('label');
    if (!target) {
      return;
    }
    target.scrollIntoView({ block: 'center', behavior: 'smooth' });
    target.classList.add('field--found');
    const dropdown = target.querySelector<HTMLButtonElement>('.dd__btn');
    if (dropdown) {
      dropdown.focus({ preventScroll: true });
      if (dropdown.getAttribute('aria-expanded') !== 'true') {
        dropdown.click();
      }
    } else {
      target.querySelector<HTMLElement>('input, select, textarea')?.focus({ preventScroll: true });
    }
    setTimeout(() => target.classList.remove('field--found'), 1800);
  }

  protected selectMaster(): void {
    this.ensureGroupOpen('project');
    this.selectedKey.set(MASTER_MODULE_KEY);
    this.error.set('');
    this.saved.set('');
    this.editing.set(null);
    this.masterDraft.set(draftFromProject(this.project()));
  }

  protected select(module: LifecycleModuleDef): void {
    this.ensureGroupOpen(this.groupKeyFor(module.key));
    this.selectedKey.set(module.key);
    this.error.set('');
    this.saved.set('');
    this.openForm(module, this.defaultRow(module));
  }

  private groupKeyFor(moduleKey: string): string {
    return (
      GROUPS.find((group) => group.modules.some((module) => module.key === moduleKey))?.key || ''
    );
  }

  protected gridColumns(module: LifecycleModuleDef): { key: string; label: string }[] {
    return displayColumns(module, 'grid');
  }

  protected isClipColumn(module: LifecycleModuleDef, key: string): boolean {
    return module.fields.some((field) => field.key === key && field.type === 'textarea');
  }

  private defaultRow(module: LifecycleModuleDef): LifecycleRecord | null {
    const latest = this.items(module)[0] || null;
    if (module.readonly || module.singleRecord) {
      // Singleton stages always open with the existing row in the form.
      return latest;
    }
    return this.canAdd() ? null : latest;
  }

  protected fieldsIn(module: LifecycleModuleDef, group: string): LifecycleField[] {
    return module.fields.filter(
      (field) =>
        field.group === group &&
        isFieldVisible(module.key, field.key, this.draft(), this.eventTypes()),
    );
  }

  /** Physical Progress: last non-blank `key` text from an older record (rows are newest first). */
  private previousText(row: LifecycleRecord, key: string): unknown {
    const rows = this.rows();
    const start = rows.findIndex((r) => r.id === row.id);
    if (start < 0) {
      return null;
    }
    for (const older of rows.slice(start + 1)) {
      const text = older[key];
      if (text != null && String(text).trim() !== '') {
        return text;
      }
    }
    return null;
  }

  protected cell(row: LifecycleRecord, key: string): string {
    let value = key === 'agency_name' ? row['agency_name'] : row[key];
    // Physical Progress grid: a blank Current Status / Remarks shows the latest earlier
    // non-blank value of the same field. A filled value always wins.
    if (
      (key === 'remarks' || key === 'update_remarks') &&
      this.selected()?.key === 'physical-progress' &&
      (value == null || String(value).trim() === '')
    ) {
      value = this.previousText(row, key);
    }
    if (key === 'event_completed') {
      return value ? 'Yes' : 'No';
    }
    if (key === 'resolution_status') {
      return (
        {
          OPEN: 'Open',
          IN_PROGRESS: 'In Progress',
          RESOLVED: 'Resolved',
          CLOSED: 'Closed',
        }[String(value)] || String(value || '—')
      );
    }
    if (value == null || value === '') {
      return '—';
    }
    if (isReportDateValue(value)) {
      return displayReportDate(String(value));
    }
    return String(value);
  }

  protected agencyLabel(agency: TenderAgencyOption): string {
    if (!agency.current_status || agency.current_status === 'ACTIVE') {
      return agency.name;
    }
    return `${agency.name} (${agency.current_status_label || agency.current_status})`;
  }

  protected consultantTypes(): ConsultantTypeOption[] {
    return this.bundle()?.consultant_types || [];
  }

  protected consultantsForSelectedType(): ConsultantOption[] {
    const typeId = Number(this.draft()['consultant_type_id'] || 0);
    return (this.bundle()?.consultants || []).filter(
      (consultant) => !typeId || consultant.consultant_type_id === typeId,
    );
  }

  protected eventTypes(): EventTypeOption[] {
    return this.bundle()?.event_types || [];
  }

  protected workTypes(): WorkTypeOption[] {
    return this.bundle()?.work_types || [];
  }

  protected factTypes(): FactTypeOption[] {
    return this.bundle()?.fact_types || [];
  }

  protected units(): UnitOption[] {
    return this.bundle()?.units || [];
  }

  protected issueCategories(): IssueCategoryOption[] {
    return this.bundle()?.issue_categories || [];
  }

  protected fileName(row: LifecycleRecord | null, key: string): string {
    return row ? String(row[key] || '') : '';
  }

  protected fileUrl(row: LifecycleRecord | null, key: string): string {
    return row ? String(row[`${key}_url`] || '') : '';
  }

  protected openFile(row: LifecycleRecord | null, key: string, event?: Event): void {
    this.protectedFiles.open(this.fileUrl(row, key), this.fileName(row, key), event);
  }

  protected bills(): LifecycleRecord[] {
    return this.bundle()?.modules?.['project-bills']?.items || [];
  }

  protected billLabel(row: LifecycleRecord): string {
    const number = row['ra_bill_number'] || `Bill #${row.id}`;
    const date = row['ra_bill_date'] || '';
    return date ? `${number} · ${date}` : String(number);
  }

  protected startNew(module: LifecycleModuleDef): void {
    if (!this.canAdd() || this.saving()) {
      return;
    }
    this.openForm(module, null);
  }

  protected openForm(module: LifecycleModuleDef, row: LifecycleRecord | null): void {
    this.error.set('');
    this.saved.set('');
    this.files.set({});
    this.cleared.set({});
    this.loadSitePhotos(row);
    const draft: Record<string, string> = {};
    for (const field of module.fields) {
      const value = row?.[field.key];
      draft[field.key] =
        field.type === 'date' ? dateInputValue(value) : value == null ? '' : String(value);
    }
    if (!row && module.key === 'project-events') {
      draft['event_completed'] = 'false';
    }
    if (!row && module.key === 'physical-progress-work') {
      draft['block_name'] = this.project()?.block || this.bundle()?.block_name || '';
    }
    if (!row && module.key === 'project-issues') {
      draft['resolution_status'] = 'OPEN';
    }
    if (!row && module.key === 'project-consultants') {
      Object.assign(draft, this.acceptedAllocationDefaults());
    }
    this.draft.set(draft);
    this.editing.set(row);
    if (row) {
      this.refreshAgencies(Number(row['agency_id'] || 0) || null);
      this.ensureAgencyOption(row);
    } else {
      this.refreshAgencies();
    }
  }

  /** Default type and consultant for a new appointment from the accepted Design Consultant allocation. */
  private acceptedAllocationDefaults(): Record<string, string> {
    const latest = [...this.allocationRows()].sort(
      (a, b) => b.attempt_number - a.attempt_number,
    )[0];
    if (!latest || latest.status !== 'ACCEPTED') {
      return {};
    }
    const consultant = (this.bundle()?.consultants || []).find(
      (item) => item.id === latest.consultant_id,
    );
    return consultant
      ? {
          consultant_type_id: String(consultant.consultant_type_id),
          consultant_id: String(consultant.id),
        }
      : {};
  }

  protected setDraft(key: string, value: string): void {
    this.draft.update((current) => {
      let next = { ...current, [key]: value };
      if (key === 'agency_id') {
        next = withAgencyRegistration(next, this.agencies());
      }
      if (key === 'consultant_type_id') {
        const selected = (this.bundle()?.consultants || []).find(
          (consultant) => consultant.id === Number(next['consultant_id'] || 0),
        );
        if (selected && selected.consultant_type_id !== Number(value || 0)) {
          next['consultant_id'] = '';
        }
      }
      if (key === 'start_date' || key === 'duration_months') {
        next['completion_date'] = completionFromStartAndDuration(
          next['start_date'],
          next['duration_months'],
        );
      }
      if (
        key === 'assumed_expenditure_amount' ||
        key === 'actual_expenditure_amount'
      ) {
        next['difference_amount'] = projectionDifference(
          next['assumed_expenditure_amount'],
          next['actual_expenditure_amount'],
        );
      }
      return next;
    });
    if (key === 'event_type_id' && !eventTakesPdf(value, this.eventTypes())) {
      // The PDF slot only exists for Utilization Certificate events.
      this.clearFile('attachment');
    }
  }

  protected setFile(key: string, file: File | null): void {
    if (file) {
      const error = this.fileLimits.errorFor(file, 'document');
      if (error) {
        this.error.set(error);
        return;
      }
    }
    this.files.update((current) => ({ ...current, [key]: file }));
    if (file) {
      this.cleared.update((current) => ({ ...current, [key]: false }));
      this.draft.update((current) => clearLifecycleReuse(current, key));
    }
  }

  protected canReuse(module: LifecycleModuleDef): boolean {
    return module.key in LIFECYCLE_REUSE;
  }

  protected onReuse(module: LifecycleModuleDef, pick: LifecycleReusePick): void {
    this.draft.update((current) => applyLifecycleReuse(module.key, current, pick));
    for (const key of reusedFileKeys(module.key, pick.option)) {
      this.files.update((current) => ({ ...current, [key]: null }));
      this.cleared.update((current) => ({ ...current, [key]: false }));
    }
  }

  protected undoReuse(key: string): void {
    this.draft.update((current) => clearLifecycleReuse(current, key));
  }

  protected onPhotoSelected(key: string, result: PhotoCaptureResult): void {
    if (key !== 'photo' && key !== 'images' && key !== 'photos') {
      this.setFile(key, result.file);
      return;
    }
    this.sitePhotos.update((photos) => [
      ...photos,
      {
        key: newPhotoKey(),
        id: null,
        url: URL.createObjectURL(result.file),
        file: result.file,
        latitude: result.latitude,
        longitude: result.longitude,
        address: result.address,
        original_name: result.file.name,
      },
    ]);
    if (result.latitude && !this.draft()['latitude']) {
      this.setDraft('latitude', result.latitude);
    }
    if (result.longitude && !this.draft()['longitude']) {
      this.setDraft('longitude', result.longitude);
    }
    if (result.address && !this.draft()['address']) {
      this.setDraft('address', result.address);
    }
  }

  protected rowPhotos(row: LifecycleRecord): SitePhoto[] {
    return photosFromRow(row);
  }

  protected openSlideshow(photos: SitePhoto[], index = 0): void {
    if (!photos.length) {
      return;
    }
    this.slideshow.set({ photos, index });
  }

  protected closeSlideshow(): void {
    this.slideshow.set(null);
  }

  protected removeSitePhoto(photo: SitePhoto): void {
    const projectId = this.project()?.id;
    const rowId = this.editing()?.id;
    if (photo.id && projectId && rowId) {
      const moduleKey = this.selected()?.key;
      const request =
        moduleKey === 'project-events'
          ? this.api.deleteProjectEventImage(projectId, rowId, photo.id)
          : moduleKey === 'physical-progress-work'
            ? this.api.deletePhysicalProgressWorkPhoto(projectId, rowId, photo.id)
            : this.api.deletePhysicalProgressPhoto(projectId, rowId, photo.id);
      request.subscribe({
        next: (res) => this.loadSitePhotos(res.item),
        error: (err) => {
          this.error.set(err?.error?.error || 'Could not remove the photo.');
        },
      });
      return;
    }
    revokePhotoUrl(photo);
    this.sitePhotos.update((photos) => photos.filter((item) => item.key !== photo.key));
  }

  protected openMap(row?: LifecycleRecord | null): void {
    const source = row || this.draft();
    const latitude = String(source?.['latitude'] || '').trim();
    const longitude = String(source?.['longitude'] || '').trim();
    const address = String(source?.['address'] || '').trim();
    if (!latitude || !longitude) {
      return;
    }
    openGoogleMapDialog(latitude, longitude, address);
  }

  protected hasMap(row?: LifecycleRecord | null): boolean {
    const source = row || this.draft();
    const lat = String(source?.['latitude'] || '').trim();
    const lng = String(source?.['longitude'] || '').trim();
    return !!(lat && lng);
  }

  protected clearFile(key: string): void {
    this.files.update((current) => ({ ...current, [key]: null }));
    this.cleared.update((current) => ({ ...current, [key]: true }));
    this.draft.update((current) => clearLifecycleReuse(current, key));
  }

  /** One slide per block of this project, built from the saved physical progress records. */
  protected exportBlocksPpt(): void {
    const project = this.project();
    if (!project || this.exportingBlocks()) {
      return;
    }
    this.exportingBlocks.set(true);
    this.error.set('');
    this.api.exportPhysicalProgressBlocks(project.id).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${project.project_name || 'Project'} - Blocks.pptx`;
        link.click();
        URL.revokeObjectURL(url);
        this.exportingBlocks.set(false);
      },
      error: async (err) => {
        let message = 'Could not export blocks PPT.';
        try {
          const text = await err?.error?.text?.();
          if (text) {
            message = JSON.parse(text).error || message;
          }
        } catch {
          /* keep default */
        }
        this.error.set(message);
        this.exportingBlocks.set(false);
      },
    });
  }

  protected save(): void {
    if (this.masterSelected()) {
      this.saveMaster();
      return;
    }
    const module = this.selected();
    const projectId = this.project()?.id;
    if (!module || !projectId || this.saving() || this.formLocked()) {
      return;
    }
    if (module.key === 'project-consultants') {
      const consultantId = Number(this.draft()['consultant_id'] || 0);
      const editingId = this.editing()?.id;
      const duplicate = this.items(module).some(
        (row) => row.id !== editingId && Number(row['consultant_id']) === consultantId,
      );
      if (consultantId && duplicate) {
        this.error.set('That consultant is already assigned to this project.');
        return;
      }
    }
    if (module.key === 'project-events') {
      const eventTypeId = Number(this.draft()['event_type_id'] || 0);
      const editingId = this.editing()?.id;
      const duplicate = this.items(module).some(
        (row) => row.id !== editingId && Number(row['event_type_id']) === eventTypeId,
      );
      if (eventTypeId && duplicate) {
        this.error.set('That event type already exists for this project.');
        return;
      }
    }
    if (module.key === 'project-key-facts') {
      const factTypeId = Number(this.draft()['fact_type_id'] || 0);
      const editingId = this.editing()?.id;
      const duplicate = this.items(module).some(
        (row) => row.id !== editingId && Number(row['fact_type_id']) === factTypeId,
      );
      if (factTypeId && duplicate) {
        this.error.set('That fact type already exists for this project.');
        return;
      }
    }
    const draftError = validateLifecycleDraft(module.key, this.draft());
    if (draftError) {
      this.error.set(draftError);
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    const payload: Record<string, string | number | null> = { ...this.draft() };
    for (const [key, cleared] of Object.entries(this.cleared())) {
      if (cleared) {
        payload[`${key}_clear`] = '1';
      }
    }
    this.api
      .saveLifecycleRow(projectId, module.key, payload, this.files(), this.editing()?.id)
      .pipe(
        switchMap((res) => {
          const pending = this.sitePhotos().filter((photo) => photo.file);
          if (
            !['physical-progress', 'physical-progress-work', 'project-events'].includes(
              module.key,
            ) ||
            !pending.length
          ) {
            return of(res);
          }
          return from(pending).pipe(
            concatMap((photo) => {
              if (module.key === 'project-events') {
                return this.api.uploadProjectEventImage(projectId, res.item.id, photo.file as File);
              }
              if (module.key === 'physical-progress-work') {
                return this.api.uploadPhysicalProgressWorkPhoto(
                  projectId,
                  res.item.id,
                  photo.file as File,
                );
              }
              return this.api.uploadPhysicalProgressPhoto(
                projectId,
                res.item.id,
                photo.file as File,
                {
                  latitude: photo.latitude,
                  longitude: photo.longitude,
                  address: photo.address,
                },
              );
            }),
            toArray(),
            map(() => res),
          );
        }),
      )
      .subscribe({
        next: (res) => {
          this.saving.set(false);
          const created = !this.editing();
          this.saved.set(created ? 'Record created.' : 'Record saved.');
          // Multi-row modules must return to a blank add form after create; otherwise the
          // next Save updates the same row and looks like it replaced the previous record.
          const keepRowId = created && !module.singleRecord ? undefined : res.item?.id;
          this.load(projectId, module.key, keepRowId);
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || err?.error?.message || 'Could not save this record.');
        },
      });
  }

  protected saveMaster(): void {
    const projectId = this.project()?.id;
    if (!projectId || this.saving() || this.formLocked()) {
      return;
    }
    const payload = payloadFromDraft(this.masterDraft());
    if (!payload['district']) {
      this.error.set('District Name is required');
      return;
    }
    if (!payload['project_name']) {
      this.error.set('Name of Project is required');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.updateProjectMaster(projectId, payload).subscribe({
      next: (res) => {
        this.saving.set(false);
        this.saved.set('Project saved.');
        this.project.set(res.project);
        this.masterDraft.set(draftFromProject(res.project));
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(
          err?.error?.error || err?.error?.message || 'Could not save project master.',
        );
      },
    });
  }

  protected askDelete(row?: LifecycleRecord | null): void {
    const target = row || this.editing();
    if (target) {
      this.confirmDelete.set(target);
    }
  }

  protected cancelDelete(): void {
    this.confirmDelete.set(null);
  }

  protected confirmRemove(): void {
    const pending = this.confirmDelete();
    const module = this.selected();
    const projectId = this.project()?.id;
    if (!pending || !module || !projectId || this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.api.deleteLifecycleRow(projectId, module.key, pending.id).subscribe({
      next: () => {
        this.saving.set(false);
        this.confirmDelete.set(null);
        const keepId = this.editing()?.id === pending.id ? undefined : this.editing()?.id;
        this.load(projectId, module.key, keepId);
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || err?.error?.message || 'Could not delete this record.');
      },
    });
  }

  private load(projectId: number, keepModule?: string, keepRowId?: number): void {
    this.loading.set(true);
    this.error.set('');
    forkJoin({
      master: this.api.projectMaster({ id: projectId, limit: 1 }),
      bundle: this.api.projectLifecycle(projectId),
      allocations: this.api.projectConsultantAllocations(projectId),
    }).subscribe({
      next: ({ master, bundle, allocations }) => {
        const row =
          master.projects.find((item) => item.id === projectId) || master.projects[0] || null;
        this.project.set(row);
        this.bundle.set(bundle);
        this.agencies.set(bundle.agencies || []);
        this.allocationRows.set(allocations.items || []);
        this.allocationCanDecide.set(allocations.can_decide);
        this.allocationError.set('');
        const requested = keepModule || this.selectedKey();
        const moduleKey =
          requested === MASTER_MODULE_KEY || this.moduleByKey(requested)
            ? requested
            : this.selectedKey();
        this.selectedKey.set(moduleKey);
        this.ensureGroupOpen(
          moduleKey === MASTER_MODULE_KEY ? 'project' : this.groupKeyFor(moduleKey),
        );
        this.masterDraft.set(draftFromProject(row));
        this.loading.set(false);
        if (moduleKey === MASTER_MODULE_KEY) {
          this.editing.set(null);
        } else {
          const module = this.moduleByKey(moduleKey);
          const records = this.items(module);
          const keep = keepRowId ? records.find((item) => item.id === keepRowId) : null;
          if (module) {
            this.openForm(module, keep || this.defaultRow(module));
          }
        }
        if (!row) {
          this.error.set('This project was not found or is outside your district access.');
        }
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(
          err?.error?.error || err?.error?.message || 'Could not load project stages.',
        );
      },
    });
  }

  private loadAllocationRows(projectId: number): void {
    this.allocationLoading.set(true);
    this.api.projectConsultantAllocations(projectId).subscribe({
      next: (response) => {
        this.allocationRows.set(response.items || []);
        this.allocationCanDecide.set(response.can_decide);
        this.allocationLoading.set(false);
      },
      error: (err) => {
        this.allocationLoading.set(false);
        this.allocationError.set(
          err?.error?.error || 'Could not refresh consultant allocation history.',
        );
      },
    });
  }

  private moduleByKey(key: string): LifecycleModuleDef | null {
    for (const group of GROUPS) {
      const match = group.modules.find((module) => module.key === key);
      if (match) {
        return match;
      }
    }
    return null;
  }

  private loadSitePhotos(row: LifecycleRecord | null): void {
    this.resetSitePhotos();
    this.sitePhotos.set(photosFromRow(row));
  }

  private resetSitePhotos(): void {
    this.sitePhotos().forEach((photo) => revokePhotoUrl(photo));
    this.sitePhotos.set([]);
  }

  private refreshAgencies(includeId?: number | null): void {
    this.api.tenderAgencyPicker(includeId).subscribe({
      next: (res) => this.agencies.set(res.items || []),
      error: () => undefined,
    });
  }

  private ensureAgencyOption(row: LifecycleRecord): void {
    const id = Number(row['agency_id'] || 0);
    if (!id || this.agencies().some((agency) => agency.id === id)) {
      return;
    }
    const name = String(row['agency_name'] || `Agency #${id}`);
    this.agencies.update((list) => [
      ...list,
      {
        id,
        name,
        current_status: String(row['agency_status'] || ''),
        current_status_label: String(row['agency_status'] || ''),
        registration_number: String(row['agency_registration_number'] || ''),
        registration_valid_to: String(row['agency_registration_valid_to'] || ''),
      },
    ]);
  }
}
