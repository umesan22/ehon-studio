import { API_BASE } from '@/api/client'
import type { DictionaryEntry } from '@/types'

async function getEntries(path: string): Promise<DictionaryEntry[]> {
  const response = await fetch(`${API_BASE}${path}`)
  if (!response.ok) {
    throw new Error(`GET ${path} failed: ${response.status}`)
  }
  return (await response.json()) as DictionaryEntry[]
}

async function putEntries(path: string, entries: DictionaryEntry[]): Promise<DictionaryEntry[]> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(entries),
  })
  if (!response.ok) {
    throw new Error(`PUT ${path} failed: ${response.status}`)
  }
  return (await response.json()) as DictionaryEntry[]
}

function bookPath(bookId: string): string {
  return `/books/${encodeURIComponent(bookId)}/dictionary`
}

export function getAppDictionary(): Promise<DictionaryEntry[]> {
  return getEntries('/dictionary')
}

export function putAppDictionary(entries: DictionaryEntry[]): Promise<DictionaryEntry[]> {
  return putEntries('/dictionary', entries)
}

export function getBookDictionary(bookId: string): Promise<DictionaryEntry[]> {
  return getEntries(bookPath(bookId))
}

export function putBookDictionary(bookId: string, entries: DictionaryEntry[]): Promise<DictionaryEntry[]> {
  return putEntries(bookPath(bookId), entries)
}
