import { Component, input } from '@angular/core';

@Component({
  selector: 'app-upload-hint',
  template: `<small class="upload-hint">{{ text() }}</small>`,
  styles: `
    .upload-hint {
      display: block;
      margin-top: 0.28rem;
      font-size: 0.75rem;
      font-weight: 500;
      color: var(--muted, #667085);
      line-height: 1.35;
    }
  `,
})
export class UploadHint {
  readonly text = input.required<string>();
}
