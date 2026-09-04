import { Component, input } from '@angular/core';

export type SpinnerSize = 'sm' | 'md' | 'lg';

@Component({
  selector: 'app-spinner',
  template: `<span class="spinner spinner--{{ size() }}" role="status" [attr.aria-label]="label()"></span>`,
  styles: `
    :host {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      line-height: 0;
    }

    .spinner {
      display: inline-block;
      border-radius: 50%;
      border-style: solid;
      border-color: currentColor;
      border-right-color: transparent;
      animation: spin 0.7s linear infinite;
    }

    .spinner--sm {
      width: 0.85rem;
      height: 0.85rem;
      border-width: 2px;
    }

    .spinner--md {
      width: 1.25rem;
      height: 1.25rem;
      border-width: 2.5px;
    }

    .spinner--lg {
      width: 1.75rem;
      height: 1.75rem;
      border-width: 3px;
    }

    @keyframes spin {
      to {
        transform: rotate(360deg);
      }
    }
  `,
})
export class Spinner {
  readonly size = input<SpinnerSize>('md');
  readonly label = input('Loading');
}
