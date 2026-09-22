import { Injectable, computed, inject, signal } from '@angular/core';
import { ReportsApiService, SoftwareSettings } from './reports-api.service';

const DEFAULT_IMAGE_MB = 10;
const DEFAULT_PDF_MB = 10;
const IMAGE_ACCEPT = '.jpg,.jpeg,image/jpeg';
const DOCUMENT_ACCEPT = '.pdf,application/pdf';

export type UploadKind = 'image' | 'document' | 'mixed';

@Injectable({ providedIn: 'root' })
export class FileLimitsService {
  private readonly api = inject(ReportsApiService);

  readonly maxImageMb = signal(DEFAULT_IMAGE_MB);
  readonly maxPdfMb = signal(DEFAULT_PDF_MB);
  readonly imageTypes = signal<string[]>(['.jpg']);
  readonly documentTypes = signal<string[]>(['.pdf']);
  readonly imageMaxBytes = computed(() => this.maxImageMb() * 1024 * 1024);
  readonly pdfMaxBytes = computed(() => this.maxPdfMb() * 1024 * 1024);
  readonly imageAccept = signal(IMAGE_ACCEPT);
  readonly documentAccept = signal(DOCUMENT_ACCEPT);
  readonly mixedAccept = computed(() => `${this.imageAccept()},${this.documentAccept()}`);
  readonly imageHint = computed(
    () => `Allowed: ${this.imageTypes().join(', ')} · up to ${this.maxImageMb()} MB`,
  );
  readonly documentHint = computed(
    () => `Allowed: ${this.documentTypes().join(', ')} · up to ${this.maxPdfMb()} MB`,
  );
  readonly mixedHint = computed(
    () =>
      `Allowed: ${this.imageTypes().join(', ')} or ${this.documentTypes().join(', ')} · image ${this.maxImageMb()} MB, PDF ${this.maxPdfMb()} MB`,
  );

  constructor() {
    this.reload();
  }

  reload(): void {
    this.api.softwareSettings().subscribe({
      next: (res) => this.apply(res),
      error: () => undefined,
    });
  }

  apply(res: Partial<SoftwareSettings>): void {
    if (res.max_image_mb) {
      this.maxImageMb.set(res.max_image_mb);
    }
    if (res.max_pdf_mb) {
      this.maxPdfMb.set(res.max_pdf_mb);
    }
    if (res.image_types?.length) {
      this.imageTypes.set(res.image_types);
    }
    if (res.document_types?.length) {
      this.documentTypes.set(res.document_types);
    }
    if (res.image_accept) {
      this.imageAccept.set(res.image_accept);
    }
    if (res.document_accept) {
      this.documentAccept.set(res.document_accept);
    }
  }

  hintFor(kind: UploadKind): string {
    if (kind === 'image') {
      return this.imageHint();
    }
    if (kind === 'document') {
      return this.documentHint();
    }
    return this.mixedHint();
  }

  acceptFor(kind: UploadKind): string {
    if (kind === 'image') {
      return this.imageAccept();
    }
    if (kind === 'document') {
      return this.documentAccept();
    }
    return this.mixedAccept();
  }

  errorFor(file: File | null | undefined, kind: UploadKind = 'mixed'): string | null {
    if (!file) {
      return null;
    }
    const name = (file.name || '').toLowerCase();
    const type = (file.type || '').toLowerCase();
    const isJpg = type === 'image/jpeg' || type === 'image/jpg' || /\.jpe?g$/.test(name);
    const isPdf = type.includes('pdf') || name.endsWith('.pdf');
    if (kind === 'image' && !isJpg) {
      return `Photo must be a ${this.imageTypes()[0] || '.jpg'} file`;
    }
    if (kind === 'document' && !isPdf) {
      return 'File must be a PDF';
    }
    if (kind === 'mixed' && !isJpg && !isPdf) {
      return `File must be a ${this.imageTypes()[0] || '.jpg'} or PDF`;
    }
    const limitMb = isJpg ? this.maxImageMb() : isPdf ? this.maxPdfMb() : this.maxPdfMb();
    if (file.size <= limitMb * 1024 * 1024) {
      return null;
    }
    const noun = isJpg ? 'Photo' : isPdf ? 'PDF' : 'File';
    return `${noun} must be ${limitMb} MB or smaller`;
  }
}
