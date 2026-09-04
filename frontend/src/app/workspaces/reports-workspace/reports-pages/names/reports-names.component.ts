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
    subtitle: 'Fixed district list. Works map here — rename and every linked row follows.',
    noun: 'district',
    add: 'Add district',
  },
  constituencies: {
    title: 'Vidhan Sabha',
    subtitle: 'Assembly segments belong to a district. Rename here and every linked work follows.',
    noun: 'Vidhan Sabha',
    add: 'Add Vidhan Sabha',
  },
  blocks: {
    title: 'Blocks',
    subtitle: 'Blocks belong to a district. Rename here and every linked work follows.',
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
    subtitle: 'Canonical agency names. Contracts map here — rename once for every work.',
    noun: 'agency',
    add: 'Add agency',
  },
  facilities: {
    title: 'Facility types',
    subtitle: 'Health facility classes used to group works on report extracts.',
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
  protected draftName = '';
  protected draftCode = '';
  protected draftDivision = '';
  protected draftRegion = '';
  protected draftReportCode = '';
  protected draftDistrictId: number | '' = '';
  protected draftClass = '';

  protected readonly copy = computed(() => COPY[this.kind()]);
  protected readonly needsDistrict = computed(() => {
    const kind = this.kind();
    return kind === 'blocks' || kind === 'constituencies';
  });
  protected readonly filtered = computed(() => {
    const search = this.q().trim().toLowerCase();
    const district = this.districtFilter();
    return this.items().filter((row) => {
      if (district && String(row.district_id || '') !== district) {
        return false;
      }
      if (!search) {
        return true;
      }
      return [row.name, row.code, row.division, row.region, row.report_code, row.district]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(search));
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
      this.closeEditor();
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

  protected openCreate(): void {
    if (!this.isAdmin) {
      return;
    }
    this.editing.set(null);
    this.draftName = '';
    this.draftCode = '';
    this.draftDivision = '';
    this.draftRegion = '';
    this.draftReportCode = '';
    this.draftClass = '';
    this.draftDistrictId = this.districtFilter() ? Number(this.districtFilter()) : '';
    this.error.set('');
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
    this.editorOpen.set(true);
  }

  protected closeEditor(): void {
    if (this.saving()) {
      return;
    }
    this.editorOpen.set(false);
    this.editing.set(null);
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
}
