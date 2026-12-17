import { describe, expect, it } from 'vitest';
import { apiErrorMessage } from './errors';

describe('apiErrorMessage', () => {
  it('turns network failures into an actionable message', () => {
    expect(apiErrorMessage(new TypeError('Failed to fetch'), 'http://localhost:8000'))
      .toBe('Could not reach the NeurIR API at http://localhost:8000. Check that the backend is running, then try again.');
  });
  it('keeps server error messages and falls back otherwise', () => {
    expect(apiErrorMessage(new Error('Search failed (502)'), 'x')).toBe('Search failed (502)');
    expect(apiErrorMessage('odd', 'x', 'Unable to run the ranking lab.')).toBe('Unable to run the ranking lab.');
  });
});
