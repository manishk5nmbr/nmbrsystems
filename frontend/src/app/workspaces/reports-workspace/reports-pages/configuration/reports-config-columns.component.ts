import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  ColumnLayoutUser,
  ReportColumnLayout,
  ReportColumnLayoutColumn,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';

@Component({
  selector: 'app-reports-config-columns',
  imports: [PageHeader, Btn, Spinner],
  templateUrl: './reports-config-columns.component.html',
  styleUrl: './reports-config-columns.component.scss',
})
export class ReportsConfigColumnsComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  private readonly columnOrder = inject(ReportsColumnOrderService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly items = signal<ReportColumnLayout[]>([]);
  protected readonly selectedCode = signal('');
  protected readonly draft = signal<ReportColumnLayoutColumn[]>([]);
  // The API's can_edit means "may change shared (non-personal) layouts": Super User only.
  private readonly sharedEditable = signal(false);
  // Admin/Super User only: look at another login's layout (read-only) and reset it.
  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly users = signal<ColumnLayoutUser[]>([]);
  protected readonly viewUserId = signal<number | null>(null);
  protected readonly viewedSource = signal<string>('');
  protected readonly confirmReset = signal(false);
  protected readonly resetting = signal(false);
  private dragIndex: number | null = null;

  protected readonly selected = computed(
    () => this.items().find((item) => item.code === this.selectedCode()) ?? null,
  );
  protected readonly groups = computed(() => {
    const groups = new Map<string, ReportColumnLayout[]>();
    for (const item of this.items()) {
      const list = groups.get(item.group) ?? [];
      list.push(item);
      groups.set(item.group, list);
    }
    return Array.from(groups.entries()).map(([group, reports]) => ({ group, reports }));
  });
  // Project View and Interactive Report layouts are personal, so every login may edit its
  // own. ABS and the other shared layouts stay Super User only (the server enforces both).
  protected readonly viewing = computed(() => this.viewUserId() !== null);
  protected readonly otherUsers = computed(() =>
    this.users().filter((user) => user.user_id !== this.auth.user()?.id),
  );
  protected readonly viewedUser = computed(
    () => this.users().find((user) => user.user_id === this.viewUserId()) ?? null,
  );
  protected readonly canEdit = computed(
    () =>
      !this.viewing() && (isPersonalLayout(this.selectedCode()) || this.sharedEditable()),
  );
  // A reset only makes sense when that login really has its own saved layout.
  protected readonly canReset = computed(
    () =>
      this.viewing() &&
      isPersonalLayout(this.selectedCode()) &&
      this.viewedSource() === 'personal',
  );
  protected readonly visibleCount = computed(
    () => this.draft().filter((col) => col.visible !== false).length,
  );

  protected reportCodeLabel(code: string): string {
    if (code.startsWith('interactive-preset-')) {
      return 'Saved report';
    }
    return code;
  }

  ngOnInit(): void {
    this.load();
    if (this.isAdmin) {
      this.loadUsers();
    }
  }

  protected loadUsers(): void {
    this.api.columnLayoutUsers().subscribe({
      next: (res) => this.users.set(res.items || []),
      error: () => this.users.set([]),
    });
  }

  /** Empty value = back to my own layout. */
  protected viewUser(value: string): void {
    const id = value ? Number(value) : null;
    this.viewUserId.set(id !== null && Number.isFinite(id) ? id : null);
    this.select(this.selectedCode());
  }

  private loadViewed(): void {
    const userId = this.viewUserId();
    const code = this.selectedCode();
    if (userId === null || !code) {
      return;
    }
    this.api.columnLayoutForUser(code, userId).subscribe({
      next: (res) => {
        // Ignore a slow response if the admin has already moved to another login or report.
        if (this.viewUserId() !== userId || this.selectedCode() !== code) {
          return;
        }
        this.viewedSource.set(res.source || '');
        this.draft.set(
          (res.columns || []).map((col) => ({ ...col, visible: col.visible !== false })),
        );
      },
      error: (err) => {
        this.viewedSource.set('');
        this.draft.set([]);
        this.error.set(err?.error?.error || 'Could not load the layout of this login.');
      },
    });
  }

  protected askReset(): void {
    this.confirmReset.set(true);
  }

  protected cancelReset(): void {
    this.confirmReset.set(false);
  }

  protected doReset(): void {
    const userId = this.viewUserId();
    const code = this.selectedCode();
    if (userId === null || !code || this.resetting() || !this.canReset() || !this.confirmReset()) {
      return;
    }
    this.resetting.set(true);
    this.api.resetColumnLayout(code, userId).subscribe({
      next: () => {
        this.resetting.set(false);
        this.confirmReset.set(false);
        this.saved.set('Personal layout deleted. This login now sees the default layout.');
        this.loadViewed();
        this.loadUsers();
      },
      error: (err) => {
        this.resetting.set(false);
        this.error.set(err?.error?.error || 'Could not reset this layout.');
      },
    });
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.columnLayouts().subscribe({
      next: (res) => {
        this.items.set(res.items || []);
        this.sharedEditable.set(!!res.can_edit);
        const current = this.selectedCode() || res.items?.[0]?.code || '';
        this.select(current);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load column layouts.');
      },
    });
  }

  protected select(code: string): void {
    const item = this.items().find((row) => row.code === code);
    this.selectedCode.set(code);
    this.confirmReset.set(false);
    if (this.viewing()) {
      this.saved.set('');
      this.error.set('');
      this.loadViewed();
      return;
    }
    this.draft.set(
      item
        ? item.columns.map((col) => ({
            ...col,
            visible: col.visible !== false,
          }))
        : [],
    );
    this.saved.set('');
    this.error.set('');
  }

  protected movable(col: ReportColumnLayoutColumn): boolean {
    return !col.pinned && this.canEdit();
  }

  protected canToggle(col: ReportColumnLayoutColumn): boolean {
    return !col.pinned;
  }

  protected toggleVisible(index: number, event: Event): void {
    event.stopPropagation();
    const col = this.draft()[index];
    if (!col || !this.canToggle(col) || !this.canEdit()) {
      return;
    }
    const nextVisible = col.visible === false;
    if (!nextVisible && this.visibleCount() <= 1) {
      this.error.set('Keep at least one column visible.');
      return;
    }
    const next = [...this.draft()];
    next[index] = { ...col, visible: nextVisible };
    this.draft.set(next);
    this.saved.set('');
    this.error.set('');
  }

  protected onDragStart(index: number, event: DragEvent): void {
    if (!this.movable(this.draft()[index])) {
      event.preventDefault();
      return;
    }
    this.dragIndex = index;
    event.dataTransfer?.setData('text/plain', String(index));
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
    }
  }

  protected onDragOver(index: number, event: DragEvent): void {
    if (this.dragIndex === null || !this.movable(this.draft()[index])) {
      return;
    }
    event.preventDefault();
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = 'move';
    }
  }

  protected onDrop(index: number, event: DragEvent): void {
    event.preventDefault();
    const from = this.dragIndex;
    this.dragIndex = null;
    if (from === null || from === index || !this.movable(this.draft()[index])) {
      return;
    }
    const next = [...this.draft()];
    const [moved] = next.splice(from, 1);
    next.splice(index, 0, moved);
    this.draft.set(next);
    this.saved.set('');
  }

  protected onDragEnd(): void {
    this.dragIndex = null;
  }

  protected resetDraft(): void {
    const item = this.selected();
    if (!item) {
      return;
    }
    this.draft.set(
      item.columns.map((col) => ({
        ...col,
        visible: col.visible !== false,
      })),
    );
    this.saved.set('');
    this.error.set('');
  }

  protected save(): void {
    const code = this.selectedCode();
    if (!code || this.saving() || !this.canEdit()) {
      return;
    }
    const visible = this.draft().filter((col) => col.visible !== false);
    if (!visible.length) {
      this.error.set('Keep at least one column visible.');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api
      .saveColumnLayout(
        code,
        this.draft().map((col) => col.key),
        this.draft()
          .filter((col) => col.visible === false)
          .map((col) => col.key),
      )
      .subscribe({
        next: (res) => {
          this.saving.set(false);
          this.items.update((rows) =>
            rows.map((row) => (row.code === res.code ? { ...row, ...res } : row)),
          );
          this.draft.set(
            (res.columns || []).map((col) => ({
              ...col,
              visible: col.visible !== false,
            })),
          );
          this.columnOrder.replace(res);
          this.saved.set('Column order and visibility saved.');
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not save column order.');
        },
      });
  }
}

/** Layouts saved per login on the server: Project View, Interactive Report and its saved reports. */
function isPersonalLayout(code: string): boolean {
  return (
    code === 'project-master' || code === 'interactive' || code.startsWith('interactive-preset-')
  );
}
