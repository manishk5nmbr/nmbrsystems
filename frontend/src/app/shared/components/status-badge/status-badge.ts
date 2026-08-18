import { Component, input } from '@angular/core';
import { ProjectStatus, STATUS_LABELS, STATUS_VARIANT } from '../../../workspaces/gpms-workspace/gpms-models/project.model';

@Component({
  selector: 'app-status-badge',
  templateUrl: './status-badge.html',
  styleUrl: './status-badge.scss',
})
export class StatusBadge {
  readonly status = input.required<ProjectStatus>();

  protected label(): string {
    return STATUS_LABELS[this.status()];
  }

  protected variant(): string {
    return STATUS_VARIANT[this.status()];
  }
}
