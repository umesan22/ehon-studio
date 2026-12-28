import { afterEach, describe, expect, it, vi } from 'vitest'
import { getSample, listSamples, sampleFileUrl } from '@/api/samples'
import type { Book } from '@/types'

function sample(id: string): Book {
  return {
    id,
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    page_count: 0,
    aspect: 'landscape',
    title: '',
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: false,
    created_at: '2026-12-11T00:00:00Z',
    pages: [],
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.resetModules()
})

describe('samples', () => {
  it('reads the list written by the build, relative to the page', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json([sample('a'), sample('b')]))
    vi.stubGlobal('fetch', fetchMock)

    const books = await listSamples()

    expect(books.map((book) => book.id)).toEqual(['a', 'b'])
    expect(fetchMock).toHaveBeenCalledWith('samples/index.json')
  })

  it('finds one sample by its id', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => json([sample('a'), sample('b')])),
    )

    expect((await getSample('b')).id).toBe('b')
    await expect(getSample('c')).rejects.toThrow('Sample c does not exist')
  })

  it('fails when the list cannot be read', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({}, 404)))

    await expect(listSamples()).rejects.toThrow('GET samples/index.json failed: 404')
  })

  it('gives the files next to the page', () => {
    expect(sampleFileUrl('a', 'page_001.wav')).toBe('samples/a/page_001.wav')
  })

  it('makes getBook and bookFileUrl read samples/ with VITE_STATIC_SAMPLES=1', async () => {
    vi.stubEnv('VITE_STATIC_SAMPLES', '1')
    vi.resetModules()
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json([sample('a')]))
    vi.stubGlobal('fetch', fetchMock)
    const { bookFileUrl, getBook } = await import('@/api/books')

    expect((await getBook('a')).id).toBe('a')
    expect(fetchMock).toHaveBeenCalledWith('samples/index.json')
    expect(bookFileUrl('a', 'page_001.png', 3)).toBe('samples/a/page_001.png')
  })
})
