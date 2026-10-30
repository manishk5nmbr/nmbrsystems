import { MASTER_EXCEL_COLUMNS } from './excel-columns';

describe('MASTER_EXCEL_COLUMNS', () => {
  const keys = MASTER_EXCEL_COLUMNS.map((col) => col.key);

  it('shows the project form Status right before Current Status', () => {
    const status = MASTER_EXCEL_COLUMNS.find((col) => col.key === 'status_label');
    expect(status).toMatchObject({ label: 'Status', editable: false, filter: true });
    expect(keys.indexOf('current_status')).toBe(keys.indexOf('status_label') + 1);
  });

  it('lists every column once', () => {
    expect(new Set(keys).size).toBe(keys.length);
  });
});
