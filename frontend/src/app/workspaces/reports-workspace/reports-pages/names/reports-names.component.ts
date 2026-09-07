import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { NameRow, ReportsApiService } from '../../reports-services/reports-api.service';

const KINDS = [
  'districts',
  'constituencies',
  'blocks',
  'schemes',
  'agencies',
  'facilities',
] as const;
type NameKind = (typeof KINDS)[number];

const COPY: Record<
  NameKind,
  { title: string; subtitle: string; noun: string; add: string }
> = {
  districts: {
    title: 'Districts',
    subtitle: 'Fixed district list. Projects map here — rename and every linked row follows.',
    noun: 'district',
    add: 'Add district',
  },
  constituencies: {
    title: 'Vidhan Sabha',
    subtitle: 'Assembly segments belong to a district. Compared with the official Vidhan Sabha list — imported names stay, mismatches are shown as suggestions.',
    noun: 'Vidhan Sabha',
    add: 'Add Vidhan Sabha',
  },
  blocks: {
    title: 'Blocks',
    subtitle: 'Blocks belong to a district. Compared with the official block list — imported names stay, mismatches are shown as suggestions.',
    noun: 'block',
    add: 'Add block',
  },
  schemes: {
    title: 'Schemes',
    subtitle: 'Source of fund. Import and cell edits match the code or this name.',
    noun: 'scheme',
    add: 'Add scheme',
  },
  agencies: {
    title: 'Agencies',
    subtitle: 'Canonical agency names. Contracts map here — rename once for every project.',
    noun: 'agency',
    add: 'Add agency',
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
  { kind: 'blocks', label: 'Blocks' },
  { kind: 'schemes', label: 'Schemes' },
  { kind: 'agencies', label: 'Agencies' },
  { kind: 'facilities', label: 'Facility types' },
];

@Component({
  selector: 'app-reports-names',
  imports: [FormsModule, Btn, Spinner, RouterLink],
  templateUrl: './reports-names.component.html',
  styleUrl: './reports-names.component.scss',
})
export class ReportsNamesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);

  protected readonly tabs = TABS;
  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly kind = signal<NameKind>('districts');
  protected readonly items = signal<NameRow[]>([]);
  protected readonly districts = signal<NameRow[]>([]);
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly editorOpen = signal(false);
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
  protected deleteConfirmOpen = false;
  protected deleteConfirmText = '';
  protected bulkDeleteOpen = false;
  protected bulkDeleteText = '';

  protected readonly copy = computed(() => COPY[this.kind()]);
  protected readonly needsDistrict = computed(() => {
    const kind = this.kind();
    return kind === 'blocks' || kind === 'constituencies';
  });
  protected readonly unusedRows = computed(() => {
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
      if (!search) {
        return true;
      }
      return [row.name, row.code, row.division, row.region, row.report_code, row.district]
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
      this.q.set('');
      this.districtFilter.set('');
      this.officialFilter.set('all');
      this.projectDir.set('');
      this.closeEditor();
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
  }

  protected toggleProjectSort(): void {
    const current = this.projectDir();
    this.projectDir.set(current === 'desc' ? 'asc' : current === 'asc' ? '' : 'desc');
  }

  protected canDelete(): boolean {
    const row = this.editing();
    return Boolean(this.isAdmin && row && !(row.projects || 0));
  }

  protected openCreate(): void {
    if (!this.isAdmin) {
      return;
    }
    this.resetBulkDelete();
    this.editing.set(null);
    this.draftName = '';
    this.draftCode = '';
    this.draftDivision = '';
    this.draftRegion = '';
    this.draftReportCode = '';
    this.draftClass = '';
    this.draftDistrictId = this.districtFilter() ? Number(this.districtFilter()) : '';
    this.error.set('');
    this.resetDeleteConfirm();
    this.editorOpen.set(true);
  }

  protected openEdit(row: NameRow): void {
    if (!this.isAdmin) {
      return;
    }
    this.editing.set(row);
    this.draftName = row.name;
    this.draftCode = row.code || '';
    this.draftDivision = row.division || '';
    this.draftRegion = row.region || '';
    this.draftReportCode = row.report_code || '';
    this.draftClass = row.major_project_class || '';
    this.draftDistrictId = row.district_id || '';
    this.error.set('');
    this.resetDeleteConfirm();
    this.editorOpen.set(true);
  }

  protected closeEditor(): void {
    if (this.saving()) {
      return;
    }
    this.editorOpen.set(false);
    this.editing.set(null);
    this.resetDeleteConfirm();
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
    const districtId = this.needsDistrict() && this.districtFilter() ? Number(this.districtFilter()) : null;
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
    if (!this.isAdmin || this.saving()) {
      return;
    }
    const name = this.draftName.trim();
    if (!name) {
      this.error.set('Name is required');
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
        this.editorOpen.set(false);
        this.editing.set(null);
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not save.');
      },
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
