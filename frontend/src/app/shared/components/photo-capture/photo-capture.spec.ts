import { TestBed } from '@angular/core/testing';
import { PhotoCapture, type PhotoCaptureResult } from './photo-capture';

function setup() {
  TestBed.configureTestingModule({ imports: [PhotoCapture] });
  const fixture = TestBed.createComponent(PhotoCapture);
  const results: PhotoCaptureResult[] = [];
  fixture.componentInstance.selected.subscribe((result) => results.push(result));
  return { cmp: fixture.componentInstance as any, results };
}

function allowLocation() {
  Object.defineProperty(globalThis.navigator, 'geolocation', {
    configurable: true,
    value: {
      getCurrentPosition: (ok: (pos: unknown) => void) =>
        ok({ coords: { latitude: 25.594095, longitude: 85.1375645 } }),
    },
  });
  globalThis.fetch = (async () => ({
    ok: true,
    json: async () => ({ locality: 'Patna', principalSubdivision: 'Bihar', countryName: 'India' }),
  })) as unknown as typeof fetch;
}

describe('PhotoCapture', () => {
  it('sends the chosen photo untouched, with its location details beside it', async () => {
    allowLocation();
    const { cmp, results } = setup();
    const file = new File([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], 'site.jpg', {
      type: 'image/jpeg',
    });

    await cmp.process(file, false);

    expect(results.length).toBe(1);
    // The very same file: nothing is drawn onto it and it is not re-encoded.
    expect(results[0].file).toBe(file);
    expect(results[0].latitude).toBe('25.5940950');
    expect(results[0].longitude).toBe('85.1375645');
    expect(results[0].address).toBe('Patna, Bihar, India');
    expect(results[0].capturedAt).toBeTruthy();
    expect(results[0].mapUrl).toContain('25.5940950');
  });

  it('still sends the photo when the location cannot be read', async () => {
    Object.defineProperty(globalThis.navigator, 'geolocation', {
      configurable: true,
      value: { getCurrentPosition: (_ok: unknown, fail: () => void) => fail() },
    });
    const { cmp, results } = setup();
    const file = new File([new Uint8Array([1, 2, 3])], 'site.jpg', { type: 'image/jpeg' });

    await cmp.process(file, false);

    expect(results.length).toBe(1);
    expect(results[0].file).toBe(file);
    expect(results[0].latitude).toBeUndefined();
  });

  it('rejects a photo over the size limit without sending it', async () => {
    allowLocation();
    const { cmp, results } = setup();
    cmp.maxBytes = () => 2;
    const file = new File([new Uint8Array([1, 2, 3, 4])], 'site.jpg', { type: 'image/jpeg' });

    await cmp.process(file, false);

    expect(results.length).toBe(0);
    expect(cmp.status()).toContain('smaller');
  });
});
