import { describe, expect, it } from 'vitest'
import { looksLikeJson, normalizeInsightText } from './insightMarkdown'

describe('normalizeInsightText', () => {
  it('returns an empty string for non-string input', () => {
    expect(normalizeInsightText()).toBe('')
    expect(normalizeInsightText(null)).toBe('')
    expect(normalizeInsightText(42)).toBe('')
  })

  it('inserts breaks before common heading, section, and bullet patterns', () => {
    const input =
      'Intro text **Summary**: something 1. **Next** more text * Bullet item'

    expect(normalizeInsightText(input)).toBe(
      'Intro text\n\n**Summary**: something\n\n1. **Next** more text\n* Bullet item'
    )
  })

  it('collapses excessive blank lines', () => {
    expect(normalizeInsightText('Hello\n\n\n\nWorld')).toBe('Hello\n\nWorld')
  })
})

describe('looksLikeJson', () => {
  it('detects json-like object and array strings', () => {
    expect(looksLikeJson('{"ok":true}')).toBe(true)
    expect(looksLikeJson('[1,2,3]')).toBe(true)
  })

  it('rejects non-json-like values', () => {
    expect(looksLikeJson('plain text')).toBe(false)
    expect(looksLikeJson('')).toBe(false)
    expect(looksLikeJson(null)).toBe(false)
  })
})
