import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import Swal from 'sweetalert2';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ConsultantType, ReportsApiService } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-consultant-types',
  imports: [FormsModule, PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-consultant-types.component.html',
  styleUrl: './reports-agency-types.component.scss',
})
export class ReportsConsultantTypesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly canEdit = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly items = signal<ConsultantType[]>([]);
  protected readonly editingId = signal<number | null>(null);
  protected draftName = '';
  protected draftActive = true;
  protected editName = '';

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.consultantTypes().subscribe({
      next: (res) => {
        this.items.set(res.items || []);
        this.canEdit.set(!!res.can_edit);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load consultant types.');
      },
    });
  }

  protected startEdit(row: ConsultantType): void {
    if (!this.canEdit() || this.saving()) {
      return;
    }
    this.editingId.set(row.id);
    this.editName = row.name;
    this.saved.set('');
    this.error.set('');
  }

  protected canAddType(): boolean {
    return !!this.draftName.trim();
  }

  protected canSaveEdit(): boolean {
    return !!this.editName.trim();
  }

  protected typeInUse(row: ConsultantType): boolean {
    return (row.consultants || 0) > 0;
  }

  protected onEditKey(event: KeyboardEvent, row: ConsultantType): void {
    if (event.key === 'Enter') {
      event.preventDefault();
      this.saveEdit(row);
    }
    if (event.key === 'Escape') {
      event.preventDefault();
      this.cancelEdit();
    }
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editName = '';
  }

  protected add(): void {
    const name = this.draftName.trim();
    if (!name || this.saving() || !this.canEdit()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.saveConsultantType({ name, is_active: this.draftActive }).subscribe({
      next: (res) => {
        this.items.update((rows) => [...rows, res.item]);
        this.draftName = '';
        this.draftActive = true;
        this.saving.set(false);
        this.saved.set('Consultant type added.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not add this consultant type.');
      },
    });
  }

  protected toggleActive(row: ConsultantType, event: Event): void {
    const input = event.target as HTMLInputElement;
    if (this.saving() || !this.canEdit()) {
      input.checked = row.is_active;
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api
      .updateConsultantType(row.id, { name: row.name, is_active: input.checked })
      .subscribe({
        next: (res) => {
          this.items.update((rows) => rows.map((item) => (item.id === row.id ? res.item : item)));
          this.saving.set(false);
          this.saved.set(
            res.item.is_active ? 'Consultant type is active.' : 'Consultant type is inactive.',
          );
        },
        error: (err) => {
          input.checked = row.is_active;
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not update this consultant type.');
        },
      });
  }

  protected saveEdit(row: ConsultantType): void {
    const name = this.editName.trim();
    if (!name || this.saving() || !this.canEdit()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.updateConsultantType(row.id, { name }).subscribe({
      next: (res) => {
        this.items.update((rows) => rows.map((item) => (item.id === row.id ? res.item : item)));
        this.saving.set(false);
        this.editingId.set(null);
        this.saved.set('Consultant type updated.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not update this consultant type.');
      },
    });
  }

  protected async remove(row: ConsultantType): Promise<void> {
    if (this.saving() || !this.canEdit() || row.consultants) {
      return;
    }
    const result = await Swal.fire({
      title: `Delete ${row.name}?`,
      text: 'This consultant type will be removed. This cannot be undone.',
      icon: 'warning',
      showCancelButton: true,
      confirmButtonText: 'Delete',
      confirmButtonColor: '#b42318',
      cancelButtonText: 'Cancel',
      focusCancel: true,
    });
    if (!result.isConfirmed || this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.deleteConsultantType(row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.saving.set(false);
        if (this.editingId() === row.id) {
          this.cancelEdit();
        }
        this.saved.set('Consultant type removed.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not remove this consultant type.');
      },
    });
  }
}
