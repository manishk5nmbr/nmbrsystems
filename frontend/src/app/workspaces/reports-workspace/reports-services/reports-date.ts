const DISPLAY_DATE = /^(\d{2})\/(\d{2})\/(\d{4})(.*)$/;
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})(.*)$/;

export function displayReportDate(value: string | null | undefined, fallback = '—'): string {
  const text = String(value || '').trim();
  if (!text) {
    return fallback;
  }
  const displayed = DISPLAY_DATE.exec(text);
  if (displayed) {
    return `${displayed[1]}/${displayed[2]}/${displayed[3]}${displayed[4] || ''}`;
  }
  const iso = ISO_DATE.exec(text);
  if (iso) {
    return `${iso[3]}/${iso[2]}/${iso[1]}${iso[4] || ''}`;
  }
  return text;
}

export function displayReportDateTime(value: string | null | undefined, fallback = '—'): string {
  const text = String(value || '').trim();
  if (!text) {
    return fallback;
  }
  const displayed = DISPLAY_DATE.exec(text);
  const iso = ISO_DATE.exec(text);
  const date = displayed
    ? `${displayed[1]}/${displayed[2]}/${displayed[3]}`
    : iso
      ? `${iso[3]}/${iso[2]}/${iso[1]}`
      : '';
  const tail = (displayed?.[4] || iso?.[4] || '').replace(/^T/, ' ').slice(0, 6);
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
  const iso = ISO_DATE.exec(text);
  return iso ? `${iso[1]}-${iso[2]}-${iso[3]}` : text;
}
