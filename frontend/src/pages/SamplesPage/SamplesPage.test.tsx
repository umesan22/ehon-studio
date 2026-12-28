import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SamplesPage from '@/pages/SamplesPage/SamplesPage'
import type { Book, Page } from '@/types'

const PAGE: Page = {
  index: 1,
  text: 'コンは もりで どんぐりを みつけました。',
  reading: '',
  ruby: [],
  warnings: [],
  image_prompt: '',
  image: 'page_001.png',
  image_with_text: 'page_001_text.png',
  narration: true,
  audio: 'page_001.wav',
  tts_engine: 'kokoro',
  status: 'done',
  failed_stage: null,
}

function sample(id: string, title: string, pages: Page[]): Book {
  return {
    id,
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    page_count: pages.length,
    aspect: 'landscape',
    title,
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: false,
    created_at: '2026-12-11T00:00:00Z',
    pages,
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function renderPage(): void {
  render(
    <MemoryRouter>
      <SamplesPage />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('SamplesPage', () => {
  it('lists the samples with their covers and links', async () => {
    const books = [sample('a', 'コンと どんぐり', [PAGE, { ...PAGE, index: 2 }]), sample('b', '', [])]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(books)))
    renderPage()

    expect(screen.getByText('読み込んでいます')).toBeDefined()
    const first = await screen.findByRole('link', { name: /コンと どんぐり/ })
    expect(first.getAttribute('href')).toBe('/books/a')
    expect(first.textContent).toContain('2ページ')
    expect(first.querySelector('img')?.getAttribute('src')).toBe('samples/a/page_001_text.png')
    // A book with no title shows what was asked for.
    expect(screen.getByRole('link', { name: /キツネの絵本/ }).querySelector('img')).toBeNull()
  })

  it('says so when there is no sample', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json([])))
    renderPage()

    expect(await screen.findByText('サンプルの絵本はまだありません')).toBeDefined()
  })

  it('shows an error when the list cannot be read', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({}, 404)))
    renderPage()

    expect((await screen.findByRole('alert')).textContent).toBe('サンプルを読み込めませんでした')
  })
})
