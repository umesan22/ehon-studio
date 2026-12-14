import type { DictionaryEntry } from './types'

export const SURFACE_MESSAGE = '表記を入力してください'
export const KANA_MESSAGE = '読みはひらがなかカタカナで入力してください'

const KANA_PATTERN = /^[ぁ-ゖァ-ヺー]+$/

export function isKana(value: string): boolean {
  return KANA_PATTERN.test(value)
}

/** The message for an entry that cannot be saved, or null. Expects trimmed values. */
export function entryError(entry: DictionaryEntry): string | null {
  if (!entry.surface) return SURFACE_MESSAGE
  if (!isKana(entry.kana)) return KANA_MESSAGE
  return null
}

/** Put an entry in the list. An entry with the same surface is overwritten in its place. */
export function upsertEntry(entries: DictionaryEntry[], entry: DictionaryEntry): DictionaryEntry[] {
  const index = entries.findIndex((item) => item.surface === entry.surface)
  if (index === -1) return [...entries, entry]
  return entries.map((item, i) => (i === index ? entry : item))
}

export function trimEntry(entry: DictionaryEntry): DictionaryEntry {
  return { surface: entry.surface.trim(), kana: entry.kana.trim(), note: entry.note.trim() }
}
