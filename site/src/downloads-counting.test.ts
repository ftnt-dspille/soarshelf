import { describe, expect, it } from 'vitest';
import { countedSlug, countingOn } from '../functions/downloads/[[path]]';

describe('download counting guard', () => {
  it('counts only package files under a slug', () => {
    expect(countedSlug('/downloads/my-item/package.zip')).toBe('my-item');
    expect(countedSlug('/downloads/my-item/icon.png')).toBeNull();
    expect(countedSlug('/downloads/Bad_Slug/x.json')).toBeNull();
  });

  it('is on by default and off only for the literal kill switch value', () => {
    expect(countingOn({ ASSETS: { fetch: async () => new Response() } })).toBe(true);
    expect(countingOn({ ASSETS: { fetch: async () => new Response() }, COUNT_DOWNLOADS: 'true' })).toBe(true);
    expect(countingOn({ ASSETS: { fetch: async () => new Response() }, COUNT_DOWNLOADS: ' False ' })).toBe(false);
  });
});
