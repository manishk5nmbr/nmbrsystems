import {
  Component,
  ElementRef,
  OnDestroy,
  effect,
  inject,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { readSiteFix, stampPhoto, type SiteFix } from './photo-location';

export interface PhotoCaptureResult {
  file: File;
  fromCamera: boolean;
  latitude?: string;
  longitude?: string;
  address?: string;
  capturedAt?: string;
  mapUrl?: string;
}

@Component({
  selector: 'app-photo-capture',
  host: {
    '[class.photo-capture--compact]': 'compact()',
    '(document:keydown.escape)': 'onEscape()',
    '(document:keydown.space)': 'onCaptureKey($event)',
    '(document:keydown.enter)': 'onCaptureKey($event)',
  },
  template: `
    <div class="photo-actions" [class.photo-actions--compact]="compact()">
      <button
        type="button"
        class="photo-btn photo-btn--camera"
        title="Take photo"
        aria-label="Take photo"
        [disabled]="disabled() || busy() || live()"
        (click)="openCamera()"
      >
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <path
            fill="currentColor"
            d="M9 3 7.17 5H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2h-3.17L15 3H9zm3 15c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5z"
          />
        </svg>
      </button>
      <button type="button" class="photo-btn" [disabled]="disabled() || busy() || live()" (click)="openGallery()">
        Choose photo
      </button>
      @if (limitHint()) {
        <small class="upload-hint">{{ limitHint() }}</small>
      }
      @if (busy() || status()) {
        <span class="photo-status">{{ status() }}</span>
      }
      <input
        #gallery
        class="hidden-file"
        type="file"
        [accept]="accept()"
        multiple
        [disabled]="disabled() || busy()"
        (change)="picked($event)"
      />
    </div>
    @if (live()) {
      <div
        #cameraOverlay
        class="camera-overlay"
        role="dialog"
        aria-modal="true"
        aria-label="Camera"
      >
        <video #preview autoplay playsinline muted [class.mirror]="facing() === 'user'"></video>
        @if (shotCount()) {
          <p class="camera-count">{{ shotCount() }} photo{{ shotCount() === 1 ? '' : 's' }} taken</p>
        }
        <div class="camera-bar">
          <button type="button" class="camera-text" (click)="closeCamera()">Cancel</button>
          <button type="button" class="shutter" title="Capture photo" aria-label="Capture photo" (click)="snap()">
            <span class="shutter__dot"></span>
            <span class="shutter__label">Capture</span>
          </button>
          <button type="button" class="camera-text" (click)="closeCamera()">Done</button>
        </div>
      </div>
    }
  `,
  styles: `
    :host {
      display: block;
    }

    :host.photo-capture--compact {
      display: inline-flex;
    }

    .photo-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 0.45rem;
      align-items: center;
    }

    .photo-btn {
      border: 1px solid #d5dbe6;
      background: #fff;
      border-radius: 8px;
      padding: 0.4rem 0.7rem;
      font: inherit;
      font-size: 0.82rem;
      font-weight: 600;
      color: #1f4e79;
      cursor: pointer;
    }

    .photo-btn--camera {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 2.45rem;
      padding: 0.32rem 0.5rem;
    }

    .photo-btn:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }

    .photo-actions--compact .photo-btn {
      border: 0;
      background: transparent;
      padding: 0;
      min-width: 0;
      font-size: 0.75rem;
    }

    .photo-status {
      font-size: 0.75rem;
      font-weight: 600;
      color: #667085;
    }

    .upload-hint {
      flex: 1 0 100%;
      font-size: 0.75rem;
      font-weight: 500;
      color: #667085;
      line-height: 1.35;
    }

    .hidden-file {
      position: absolute;
      width: 1px;
      height: 1px;
      padding: 0;
      margin: -1px;
      overflow: hidden;
      clip: rect(0, 0, 0, 0);
      white-space: nowrap;
      border: 0;
    }

    .camera-overlay {
      position: fixed;
      inset: 0;
      z-index: 2000;
      display: block;
      width: 100vw;
      height: 100dvh;
      max-height: 100dvh;
      overflow: hidden;
      background: #0b1220;
    }

    video {
      position: absolute;
      inset: 0 0 5.75rem 0;
      width: 100%;
      height: auto;
      max-height: calc(100dvh - 5.75rem);
      object-fit: contain;
      background: #000;
    }

    video.mirror {
      transform: scaleX(-1);
    }

    .camera-count {
      position: absolute;
      top: 0.85rem;
      left: 50%;
      z-index: 2;
      margin: 0;
      transform: translateX(-50%);
      padding: 0.28rem 0.7rem;
      border-radius: 999px;
      background: rgb(8 15 28 / 0.72);
      color: #fff;
      font-size: 0.8rem;
      font-weight: 700;
    }

    .camera-bar {
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      z-index: 2;
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      align-items: center;
      gap: 1rem;
      min-height: 5.75rem;
      padding: 0.75rem 1.1rem calc(0.85rem + env(safe-area-inset-bottom, 0px));
      background: rgb(8 15 28 / 0.96);
      box-shadow: 0 -8px 24px rgb(0 0 0 / 0.35);
    }

    .camera-text {
      border: 0;
      background: none;
      color: #fff;
      font: inherit;
      font-size: 0.95rem;
      font-weight: 700;
      cursor: pointer;
      justify-self: start;
    }

    .camera-text:last-child {
      justify-self: end;
    }

    .camera-text:disabled {
      opacity: 0;
      cursor: default;
    }

    .shutter {
      display: inline-flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 0.2rem;
      min-width: 4.6rem;
      border: 0;
      background: none;
      color: #fff;
      cursor: pointer;
      font: inherit;
    }

    .shutter__dot {
      width: 3.2rem;
      height: 3.2rem;
      border-radius: 50%;
      border: 4px solid #fff;
      background: #e11d48;
      box-shadow: 0 0 0 4px rgb(255 255 255 / 0.18);
    }

    .shutter__label {
      font-size: 0.78rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
    }
  `,
})
export class PhotoCapture implements OnDestroy {
  readonly disabled = input(false);
  readonly compact = input(false);
  readonly maxBytes = input(0);
  readonly accept = input('.jpg,.jpeg,image/jpeg');
  readonly hint = input('');
  readonly selected = output<PhotoCaptureResult>();

  protected readonly busy = signal(false);
  protected readonly status = signal('');
  protected readonly live = signal(false);
  protected readonly facing = signal<'environment' | 'user'>('environment');
  protected readonly canFlip = signal(false);
  protected readonly shotCount = signal(0);

  private readonly hostEl = inject(ElementRef<HTMLElement>);
  private readonly gallery = viewChild<ElementRef<HTMLInputElement>>('gallery');
  private readonly preview = viewChild<ElementRef<HTMLVideoElement>>('preview');
  private readonly cameraOverlay = viewChild<ElementRef<HTMLElement>>('cameraOverlay');
  private readonly stream = signal<MediaStream | null>(null);
  private pendingFix: Promise<SiteFix | null> | null = null;

  constructor() {
    effect(() => {
      const overlay = this.cameraOverlay()?.nativeElement;
      if (overlay && overlay.parentElement !== document.body) {
        document.body.appendChild(overlay);
      }
      const video = this.preview()?.nativeElement;
      const stream = this.stream();
      if (!video || !stream) {
        return;
      }
      if (video.srcObject !== stream) {
        video.srcObject = stream;
      }
      void video.play();
    });
  }

  ngOnDestroy(): void {
    this.stopStream();
    this.parkOverlay();
  }

  protected async openCamera(): Promise<void> {
    this.status.set('');
    this.pendingFix = readSiteFix();
    this.shotCount.set(0);
    try {
      await this.startStream(this.facing());
      this.live.set(true);
      await this.refreshFlip();
    } catch (err) {
      this.pendingFix = null;
      this.stopStream();
      this.live.set(false);
      this.status.set(this.cameraError(err));
    }
  }

  protected openGallery(): void {
    this.status.set('');
    this.pendingFix = readSiteFix();
    this.gallery()?.nativeElement.click();
  }

  protected closeCamera(): void {
    this.stopStream();
    this.parkOverlay();
    this.live.set(false);
    this.pendingFix = null;
  }

  onEscape(): void {
    if (this.live()) {
      this.closeCamera();
    }
  }

  onCaptureKey(event: Event): void {
    if (!this.live()) {
      return;
    }
    event.preventDefault();
    this.snap();
  }

  protected async flip(): Promise<void> {
    if (!this.canFlip()) {
      return;
    }
    const next = this.facing() === 'environment' ? 'user' : 'environment';
    try {
      await this.startStream(next);
      this.facing.set(next);
    } catch {
      this.status.set('Could not switch camera.');
    }
  }

  protected snap(): void {
    const video = this.preview()?.nativeElement;
    if (!video || !video.videoWidth) {
      return;
    }
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      return;
    }
    if (this.facing() === 'user') {
      ctx.translate(canvas.width, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      if (!blob) {
        return;
      }
      const file = new File([blob], `progress-photo-${Date.now()}.jpg`, {
        type: 'image/jpeg',
        lastModified: Date.now(),
      });
      this.shotCount.update((count) => count + 1);
      this.pendingFix = readSiteFix();
      void this.process(file, true);
    }, 'image/jpeg', 0.92);
  }

  protected async picked(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const files = [...(input.files || [])];
    input.value = '';
    if (!files.length) {
      this.pendingFix = null;
      return;
    }
    for (const file of files) {
      this.pendingFix = readSiteFix();
      await this.process(file, false);
    }
  }

  protected limitHint(): string {
    if (this.hint()) {
      return this.hint();
    }
    const limit = this.maxBytes();
    if (!limit) {
      return 'Allowed: .jpg';
    }
    const mb = Math.max(1, Math.round(limit / (1024 * 1024)));
    return `Allowed: .jpg · up to ${mb} MB`;
  }

  private async process(file: File, fromCamera: boolean): Promise<void> {
    if (!fromCamera && !this.isJpg(file)) {
      this.status.set('Photo must be a .jpg file');
      return;
    }
    const limit = this.maxBytes();
    if (limit && file.size > limit) {
      this.status.set(this.sizeError(limit));
      return;
    }
    const showBusy = !this.live();
    if (showBusy) {
      this.busy.set(true);
      this.status.set('Reading location…');
    }
    try {
      const fix = await (this.pendingFix || readSiteFix());
      this.pendingFix = showBusy ? null : this.pendingFix;
      if (showBusy) {
        this.status.set('Stamping photo…');
      }
      const stamped = await stampPhoto(file, fix);
      if (limit && stamped.size > limit) {
        this.status.set(this.sizeError(limit));
        return;
      }
      this.selected.emit({
        file: stamped,
        fromCamera,
        latitude: fix?.latitude,
        longitude: fix?.longitude,
        address: fix?.address,
        capturedAt: fix?.capturedAt,
        mapUrl: fix?.mapUrl,
      });
    } finally {
      if (showBusy) {
        this.busy.set(false);
        if (!this.status().startsWith('Photo must be')) {
          this.status.set('');
        }
      }
    }
  }

  private isJpg(file: File): boolean {
    const name = (file.name || '').toLowerCase();
    const type = (file.type || '').toLowerCase();
    return type === 'image/jpeg' || type === 'image/jpg' || /\.jpe?g$/.test(name);
  }

  private sizeError(limit: number): string {
    const mb = Math.max(1, Math.round(limit / (1024 * 1024)));
    return `Photo must be ${mb} MB or smaller`;
  }

  private parkOverlay(): void {
    const overlay = this.cameraOverlay()?.nativeElement;
    if (overlay && overlay.parentElement === document.body) {
      this.hostEl.nativeElement.appendChild(overlay);
    }
  }

  private async startStream(facing: 'environment' | 'user'): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Camera is not supported in this browser.');
    }
    this.stopStream();
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: { ideal: facing },
        width: { ideal: 1920 },
        height: { ideal: 1080 },
      },
    });
    this.stream.set(stream);
  }

  private stopStream(): void {
    const stream = this.stream();
    stream?.getTracks().forEach((track) => track.stop());
    this.stream.set(null);
    const video = this.preview()?.nativeElement;
    if (video) {
      video.srcObject = null;
    }
  }

  private async refreshFlip(): Promise<void> {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      this.canFlip.set(devices.filter((device) => device.kind === 'videoinput').length > 1);
    } catch {
      this.canFlip.set(false);
    }
  }

  private cameraError(err: unknown): string {
    const name = err instanceof DOMException ? err.name : '';
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      return 'Camera permission was denied. Allow camera access, or use Choose photo.';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return 'No camera was found. Plug in a webcam, or use Choose photo.';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return 'The camera is in use by another app.';
    }
    if (err instanceof Error && err.message) {
      return err.message;
    }
    return 'Could not open the camera. Use Choose photo instead.';
  }
}
