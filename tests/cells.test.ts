import { describe, expect, test } from 'claude-code/testing'

import { fit } from '../hooks/lib/format'
import { cells, clip } from '../hooks/lib/theme'

const FAMILY = '\u{1f468}\u200d\u{1f469}\u200d\u{1f467}'

const WIDTHS: readonly (readonly [string, string, number])[] = [
  ['empty', '', 0],
  ['ascii', 'abc 123', 7],
  ['a keycap digit, the only ASCII a variation selector widens', '1\ufe0f\u20e3', 3],
  ['the last code point below the ranges', '\u02ff', 1],
  ['the first zero-width code point', 'e\u0300', 1],
  ['the last combining mark, and the one after it', 'e\u036f\u0370', 2],
  ['a text symbol, plain and with a selector', '\u2709 \u2709\ufe0f', 4],
  ['wide BMP', '\u23f3\u4e2d\uff01', 6],
  ['the edges of the CJK block', '\u2e80\u303e\u303f', 5],
  ['astral emoji', '\u{1f989}\u{1f33f}', 4],
  ['a skin tone', '\u{1f44d}\u{1f3fd}', 2],
  ['a ZWJ family drawn as one glyph', FAMILY, 2],
  ['a tag sequence', '\u{1f3f4}\u{e0067}\u{e007f}', 2],
  ['a lone surrogate', 'a\ud83db', 3],
]

describe('cell widths', () => {
  for (const [name, text, width] of WIDTHS) {
    test(name, async () => {
      expect(cells(text)).toBe(width)
    })
  }

  test('clip keeps a selector with its symbol and never splits a code point', async () => {
    expect([clip('\u2709\ufe0fab', 1), clip('\u2709\ufe0fab', 2), clip('\u2709\ufe0fab', 3)]).toEqual(['', '\u2709\ufe0f', '\u2709\ufe0fa'])
    expect([clip('a\u{1f989}b', 2), clip('a\u{1f989}b', 3), clip('abc', 0), clip('abc', 9)]).toEqual(['a', 'a\u{1f989}', '', 'abc'])
    expect(clip('e\u0301e\u0301', 1)).toBe('e\u0301')
  })

  test('fit cuts at the width, counts zero-width text as none, and collapses whitespace', async () => {
    expect([fit('a  b\n c ', 5), fit('abcdef', 5), fit('abcdef', 1), fit('abcdef', 0)]).toEqual(['a b c', 'abcd…', 'a', ''])
    expect(fit(`${'\u0301'.repeat(500)}ab`, 2)).toBe(`${'\u0301'.repeat(500)}ab`)
    expect(fit(FAMILY, 2)).toBe(FAMILY)
    expect(fit('ERROR line of a pasted log '.repeat(2_000), 20)).toBe('ERROR line of a pas…')
  })
})
