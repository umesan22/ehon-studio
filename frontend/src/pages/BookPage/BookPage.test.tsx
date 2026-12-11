import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '../../api/client'
import type { Book, Page, ProgressEvent } from '../../types'
import BookPage from './BookPage'
import NewBookPage from '../NewBookPage/NewBookPage'

class FakeEventSource {
  static instances: FakeEventSource[] = []
  url: string
  onmessage: ((message: MessageEvent<string>) => void) | null = null

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  close(): void {}

  emit(stage: ProgressEvent['stage']): void {
    const event: ProgressEvent = { stage, label: stage, stage_percent: 100, overall_percent: 100, message: '' }
    act(() => {
      this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
    })
  }
}

const DONE_PAGE: Page = {
  index: 1,
  text: 'きつねが もりを あるきました。',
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

const PENDING_PAGE: Page = {
  ...DONE_PAGE,
  text: '',
  image: null,
  image_with_text: null,
  audio: null,
  tts_engine: null,
  status: 'pending',
}

function book(pages: Page[]): Book {
  return {
    id: 'b1',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    created_at: '2026-12-11T00:00:00Z',
    pages,
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function renderBookPage(state?: unknown): void {
  render(
    <MemoryRouter initialEntries={[{ pathname: '/books/b1', state }]}>
      <Routes>
        <Route path="/books/:id" element={<BookPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

function image(): HTMLImageElement {
  return screen.getByRole('img') as HTMLImageElement
}

beforeEach(() => {
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('BookPage', () => {
  it('loads the book and shows its pages', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE, { ...DONE_PAGE, index: 2 }])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage()

    expect(screen.getByText('読み込んでいます')).toBeDefined()
    expect(await screen.findByRole('heading', { name: 'キツネの絵本' })).toBeDefined()
    expect(screen.getAllByRole('article').map((a) => a.getAttribute('aria-label'))).toEqual(['1ページ', '2ページ'])
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/books/b1`)
  })

  it('shows an error when the book cannot be loaded', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({ detail: 'book not found' }, 404)))
    renderBookPage()

    expect((await screen.findByRole('alert')).textContent).toBe(
      '絵本を読み込めませんでした。サーバーの状態を確かめてください',
    )
  })

  it('follows the job of the new book and loads the made page again', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(book([PENDING_PAGE])))
      .mockResolvedValueOnce(json(book([DONE_PAGE])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage({ jobId: 'j1', pageIndex: 1 })

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j1/events`)

    FakeEventSource.instances[0].emit('done')

    expect(await screen.findByText(DONE_PAGE.text)).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(image().src).toBe(`${API_BASE}/books/b1/files/page_001_text.png?r=1`)
  })

  it('does not follow the job again once the page is made', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
    renderBookPage({ jobId: 'j1', pageIndex: 1 })

    expect(await screen.findByText(DONE_PAGE.text)).toBeDefined()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('says the page is being made when its job is unknown', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([PENDING_PAGE]))))
    renderBookPage()

    expect(await screen.findByText('このページを作っています')).toBeDefined()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('receives the job of the first page from the new book screen', async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input)
      if (init?.method === 'POST' && url.endsWith('/books')) return json(book([]), 201)
      if (init?.method === 'POST') return json({ job_id: 'j7', page_index: 1 }, 202)
      return json(book([PENDING_PAGE]))
    })
    vi.stubGlobal('fetch', fetchMock)
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<NewBookPage />} />
          <Route path="/books/:id" element={<BookPage />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText('作りたい絵本'), { target: { value: 'キツネの絵本' } })
    fireEvent.click(screen.getByRole('button', { name: '絵本を作る' }))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j7/events`)
  })
})
