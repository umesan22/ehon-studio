import type { AgeRange } from '@/types'

// The same values as AGE_RULES in backend/ehon/models/age_rules.py.
// When the backend changes them, change them here too.
export const MAX_CHARS: Record<AgeRange, number> = {
  '0-2': 20,
  '3-5': 50,
  '6-8': 100,
  '9-11': 150,
  '12+': 200,
}

// The labels of AGE_RULES in backend/ehon/models/age_rules.py.
export const AGE_LABELS: Record<AgeRange, string> = {
  '0-2': '0〜2歳',
  '3-5': '3〜5歳',
  '6-8': '6〜8歳',
  '9-11': '9〜11歳',
  '12+': '12歳〜',
}

// The characters Python's re takes as \s in str, as count_chars in the backend does.
// Not JS's \s: it also takes U+FEFF but not U+001C-U+001F or U+0085.
// oxlint-disable-next-line no-control-regex -- U+001C-U+001F are spaces to Python.
const SPACES = /[\t-\r\x1c-\x20\x85\xa0\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}]/gu

export function countChars(text: string): number {
  return [...text.replace(SPACES, '')].length
}
