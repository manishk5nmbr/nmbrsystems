/**
 * Local `ng serve` (:4200) talks to Django on :8000.
 * Production traffic is same-origin `/api` through nginx.
 */
export const API_ORIGIN =
  globalThis.location?.port === '4200' ? 'http://localhost:8000' : '';
