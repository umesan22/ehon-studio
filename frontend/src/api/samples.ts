import type { Book } from '../types'

// Built with VITE_STATIC_SAMPLES=1 for GitHub Pages: no server, the books come from samples/.
export const STATIC_SAMPLES: boolean = import.meta.env.VITE_STATIC_SAMPLES === '1'

// Relative to the page, so the site works under any path. Written by the build (vite.config.ts).
const INDEX_URL = 'samples/index.json'

export async function listSamples(): Promise<Book[]> {
  const response = await fetch(INDEX_URL)
  if (!response.ok) {
    throw new Error(`GET ${INDEX_URL} failed: ${response.status}`)
  }
  return (await response.json()) as Book[]
}

export async function getSample(bookId: string): Promise<Book> {
  const book = (await listSamples()).find((sample) => sample.id === bookId)
  if (!book) {
    throw new Error(`Sample ${bookId} does not exist`)
  }
  return book
}

export function sampleFileUrl(bookId: string, name: string): string {
  return `samples/${encodeURIComponent(bookId)}/${encodeURIComponent(name)}`
}
