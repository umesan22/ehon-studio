import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useEffect } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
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
    title: '',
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

// The history state of the shown entry, set by LocationState.
let historyState: unknown

function LocationState() {
  const { state } = useLocation()
  useEffect(() => {
    historyState = state
  }, [state])
  return null
}

function renderBookPage(state?: unknown): void {
  render(
    <MemoryRouter initialEntries={[{ pathname: '/books/b1', state }]}>
      <Routes>
        <Route
          path="/books/:id"
          element={
            <>
              <BookPage />
              <LocationState />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  )
}

function image(): HTMLImageElement {
  return screen.getByRole('img') as HTMLImageElement
}

function shownPage(): string | null {
  return screen.getByRole('article').getAttribute('aria-label')
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

let pause: ReturnType<typeof vi.fn<() => void>>

beforeEach(() => {
  historyState = undefined
  // jsdom does not play media.
  pause = vi.fn<() => void>()
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(pause)
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('BookPage', () => {
  it('loads the book and shows its pages', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE, { ...DONE_PAGE, index: 2 }])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage()

    expect(screen.getByText('読み込んでいます')).toBeDefined()
    expect(await screen.findByRole('heading', { name: 'キツネの絵本' })).toBeDefined()
    expect(shownPage()).toBe('1ページ')
    expect(screen.getByText('1 / 2')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/books/b1`)
  })

  it('shows the title decided for the book', async () => {
    const titled: Book = { ...book([DONE_PAGE]), title: 'コンと どんぐり' }
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(titled)))
    renderBookPage()

    expect(await screen.findByRole('heading', { name: 'コンと どんぐり' })).toBeDefined()
  })

  it('turns the pages with 前へ and 次へ', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2 }, { ...DONE_PAGE, index: 3 }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage()
    await screen.findByText('1 / 3')

    fireEvent.click(button('次へ'))
    expect(shownPage()).toBe('2ページ')
    expect(screen.getByText('2 / 3')).toBeDefined()

    fireEvent.click(button('次へ'))
    expect(shownPage()).toBe('3ページ')
    expect(button('次へ').disabled).toBe(true)

    fireEvent.click(button('前へ'))
    fireEvent.click(button('前へ'))
    expect(shownPage()).toBe('1ページ')
    expect(button('前へ').disabled).toBe(true)
  })

  it('shows the page made on the new book screen first', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2 }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage({ jobId: 'j1', pageIndex: 2 })

    expect(await screen.findByText('2 / 2')).toBeDefined()
    expect(shownPage()).toBe('2ページ')
  })

  it('makes the next page, shows it and follows its job', async () => {
    const second: Page = { ...PENDING_PAGE, index: 2 }
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(book([DONE_PAGE])))
      .mockResolvedValueOnce(json({ job_id: 'j2', page_index: 2 }, 202))
      .mockResolvedValueOnce(json(book([DONE_PAGE, second])))
      .mockResolvedValueOnce(json(book([DONE_PAGE, { ...DONE_PAGE, index: 2, text: 'つぎの ページ。' }])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage()
    await screen.findByText('1 / 1')

    fireEvent.click(button('次のページを作る'))

    expect(await screen.findByText('2 / 2')).toBeDefined()
    expect(fetchMock).toHaveBeenNthCalledWith(2, `${API_BASE}/books/b1/pages`, { method: 'POST' })
    expect(shownPage()).toBe('2ページ')
    expect(button('次のページを作る').disabled).toBe(true)
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j2/events`)

    FakeEventSource.instances[0].emit('done')

    expect(await screen.findByText('つぎの ページ。')).toBeDefined()
    expect(button('次のページを作る').disabled).toBe(false)
  })

  it('keeps the job of the added page in the history', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(book([DONE_PAGE])))
      .mockResolvedValueOnce(json({ job_id: 'j2', page_index: 2 }, 202))
      .mockResolvedValue(json(book([DONE_PAGE, { ...PENDING_PAGE, index: 2 }])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage({ jobId: 'j1', pageIndex: 1 })
    await screen.findByText('1 / 1')

    fireEvent.click(button('次のページを作る'))

    await vi.waitFor(() => expect(historyState).toEqual({ jobId: 'j2', pageIndex: 2 }))
    expect(await screen.findByText('2 / 2')).toBeDefined()
  })

  it('stops the audio of the page left behind', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2, audio: 'page_002.wav' }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage()
    await screen.findByText('1 / 2')
    const first = screen.getByRole('article', { name: '1ページ' })
    const audio = first.querySelector('audio')
    fireEvent.click(within(first).getByRole('button', { name: '読み上げを聞く' }))
    expect(within(first).getByRole('button', { name: '止める' })).toBeDefined()
    pause.mockClear()

    fireEvent.click(button('次へ'))

    expect(pause.mock.contexts).toContain(audio)
  })

  it('keeps following the job of a page while another page is shown', async () => {
    const pages = [DONE_PAGE, { ...PENDING_PAGE, index: 2 }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage({ jobId: 'j1', pageIndex: 2 })
    await screen.findByText('2 / 2')
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))

    fireEvent.click(button('前へ'))

    expect(shownPage()).toBe('1ページ')
    expect(FakeEventSource.instances).toHaveLength(1)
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
