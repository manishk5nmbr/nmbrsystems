import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import Swal from 'sweetalert2';
import { Btn } from '../../../../shared/components/btn/btn';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsApiService, WorkType } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-work-types',
  imports: [FormsModule, PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-work-types.component.html',
  styleUrl: './reports-agency-types.component.scss',
})
export class ReportsWorkTypesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly canEdit = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly items = signal<WorkType[]>([]);
  protected readonly editingId = signal<number | null>(null);
  protected draftName = '';
  protected draftActive = true;
  protected editName = '';

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.api.workTypes().subscribe({
      next: (res) => {
        this.items.set(res.items || []);
        this.canEdit.set(!!res.can_edit);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load work types.');
      },
    });
  }

  protected add(): void {
    const name = this.draftName.trim();
    if (!name || this.saving() || !this.canEdit()) return;
    this.saving.set(true);
    this.error.set('');
    this.api.saveWorkType({ name, is_active: this.draftActive }).subscribe({
      next: (res) => {
        this.items.update((rows) => [...rows, res.item]);
        this.draftName = '';
        this.draftActive = true;
        this.saving.set(false);
        this.saved.set('Work type added.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not add this work type.');
      },
    });
  }

  protected startEdit(row: WorkType): void {
    this.editingId.set(row.id);
    this.editName = row.name;
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editName = '';
  }

  protected saveEdit(row: WorkType): void {
    const name = this.editName.trim();
    if (!name || this.saving() || !this.canEdit()) return;
    this.saving.set(true);
    this.error.set('');
    this.api.updateWorkType(row.id, { name }).subscribe({
      next: (res) => {
        this.items.update((rows) => rows.map((item) => (item.id === row.id ? res.item : item)));
        this.saving.set(false);
        this.cancelEdit();
        this.saved.set('Work type updated.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not update this work type.');
      },
    });
  }

  protected toggleActive(row: WorkType, event: Event): void {
    const input = event.target as HTMLInputElement;
    if (this.saving() || !this.canEdit()) {
      input.checked = row.is_active;
      return;
    }
    this.saving.set(true);
    this.api.updateWorkType(row.id, { name: row.name, is_active: input.checked }).subscribe({
      next: (res) => {
        this.items.update((rows) => rows.map((item) => (item.id === row.id ? res.item : item)));
        this.saving.set(false);
      },
      error: (err) => {
        input.checked = row.is_active;
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not update this work type.');
      },
    });
  }

  protected async remove(row: WorkType): Promise<void> {
    if (this.saving() || !this.canEdit() || row.progress_rows) return;
    const result = await Swal.fire({
      title: `Delete ${row.name}?`,
      text: 'This work type will be removed. This cannot be undone.',
      icon: 'warning',
      showCancelButton: true,
      confirmButtonText: 'Delete',
      confirmButtonColor: '#b42318',
    });
    if (!result.isConfirmed) return;
    this.saving.set(true);
    this.api.deleteWorkType(row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.saving.set(false);
        this.saved.set('Work type removed.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not remove this work type.');
      },
    });
  }
}
