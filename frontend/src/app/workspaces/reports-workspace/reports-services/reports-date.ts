const DISPLAY_DATE = /^(\d{2})\/(\d{2})\/(\d{4})(.*)$/;
const DASH_DATE = /^(\d{2})-(\d{2})-(\d{4})(.*)$/;
const DOT_DATE = /^(\d{2})\.(\d{2})\.(\d{4})(.*)$/;
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})(.*)$/;

function fromDayFirst(
  day: string,
  month: string,
  year: string,
  tail = '',
): string {
  return `${day}/${month}/${year}${tail || ''}`;
}

/** Normalize any common API/date string to DD/MM/YYYY for display. */
export function displayReportDate(value: string | null | undefined, fallback = '—'): string {
  const text = String(value || '').trim();
  if (!text) {
    return fallback;
  }
  const displayed = DISPLAY_DATE.exec(text);
  if (displayed) {
    return fromDayFirst(displayed[1], displayed[2], displayed[3], displayed[4] || '');
  }
  const dashed = DASH_DATE.exec(text);
  if (dashed) {
    return fromDayFirst(dashed[1], dashed[2], dashed[3], dashed[4] || '');
  }
  const dotted = DOT_DATE.exec(text);
  if (dotted) {
    return fromDayFirst(dotted[1], dotted[2], dotted[3], dotted[4] || '');
  }
  const iso = ISO_DATE.exec(text);
  if (iso) {
    return fromDayFirst(iso[3], iso[2], iso[1], iso[4] || '');
  }
  return text;
}

export function displayReportDateTime(value: string | null | undefined, fallback = '—'): string {
  const text = String(value || '').trim();
  if (!text) {
    return fallback;
  }
  const displayed = DISPLAY_DATE.exec(text);
  const dashed = DASH_DATE.exec(text);
  const dotted = DOT_DATE.exec(text);
  const iso = ISO_DATE.exec(text);
  const date = displayed
    ? fromDayFirst(displayed[1], displayed[2], displayed[3])
    : dashed
      ? fromDayFirst(dashed[1], dashed[2], dashed[3])
      : dotted
        ? fromDayFirst(dotted[1], dotted[2], dotted[3])
        : iso
          ? fromDayFirst(iso[3], iso[2], iso[1])
          : '';
  const tail = (displayed?.[4] || dashed?.[4] || dotted?.[4] || iso?.[4] || '')
    .replace(/^T/, ' ')
    .slice(0, 6);
  return date ? `${date}${tail}` : text;
}

/** Convert API display dates to the ISO value required by native date inputs. */
export function dateInputValue(value: unknown): string {
  const text = String(value ?? '').trim();
  if (!text) {
    return '';
  }
  const displayed = DISPLAY_DATE.exec(text);
  if (displayed) {
    return `${displayed[3]}-${displayed[2]}-${displayed[1]}`;
  }
  const dashed = DASH_DATE.exec(text);
  if (dashed) {
    return `${dashed[3]}-${dashed[2]}-${dashed[1]}`;
  }
  const dotted = DOT_DATE.exec(text);
  if (dotted) {
    return `${dotted[3]}-${dotted[2]}-${dotted[1]}`;
  }
  const iso = ISO_DATE.exec(text);
  return iso ? `${iso[1]}-${iso[2]}-${iso[3]}` : text;
}

/** True when a value looks like a calendar date we should show as DD/MM/YYYY. */
export function isReportDateValue(value: unknown): boolean {
  const text = String(value ?? '').trim();
  if (!text) {
    return false;
  }
  return !!(
    DISPLAY_DATE.exec(text) ||
    DASH_DATE.exec(text) ||
    DOT_DATE.exec(text) ||
    ISO_DATE.exec(text)
  );
}
