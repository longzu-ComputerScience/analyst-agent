import { expect, it } from 'vitest';
import { revealText } from '../src/components/ProgressiveText';

it('reveals progressively and eventually returns the complete text', () => {
  const text = 'Mình tìm thấy kết quả phù hợp.';
  expect(revealText(text, 0)).toBe('');
  expect(revealText(text, 120).length).toBeGreaterThan(0);
  expect(revealText(text, 120).length).toBeLessThan(text.length);
  expect(revealText(text, 10000)).toBe(text);
});

it('does not split Vietnamese combining accents or emoji', () => {
  expect(revealText('a\u0301🙂', 24)).toBe('a\u0301');
  expect(revealText('a\u0301🙂', 48)).toBe('a\u0301🙂');
});
