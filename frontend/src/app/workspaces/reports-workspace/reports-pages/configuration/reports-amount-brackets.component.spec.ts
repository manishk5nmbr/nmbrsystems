import { bracketLabels, parseEdges } from './reports-amount-brackets.component';

describe('amount bracket edges', () => {
  it('sorts and de-duplicates', () => {
    expect(parseEdges('10, 1, 0.5, 1')).toEqual([0.5, 1, 10]);
  });

  it('rejects empty, zero and text', () => {
    expect(parseEdges('')).toBeNull();
    expect(parseEdges('0, 5')).toBeNull();
    expect(parseEdges('1, abc')).toBeNull();
  });

  it('labels brackets like the dashboard', () => {
    expect(bracketLabels([0.5, 1, 500])).toEqual(['< 0.5', '0.5 – 1', '1 – 500', '≥ 500']);
  });
});
