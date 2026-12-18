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

// The code points Python's re takes as \s in str, as count_chars in the backend does.
// Not JS's \s: it also takes U+FEFF but not U+001C-U+001F or U+0085.
const SPACES: ReadonlySet<number> = new Set([
  0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x85, 0xa0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003,
  0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
])

export function countChars(text: string): number {
  let count = 0
  for (const char of text) {
    if (!SPACES.has(char.codePointAt(0) ?? 0)) count += 1
  }
  return count
}
