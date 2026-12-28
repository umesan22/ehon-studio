import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import BookPage from '@/pages/BookPage/BookPage'
import NewBookPage from '@/pages/NewBookPage/NewBookPage'
import type { Book, Page, ProgressEvent } from '@/types'

class FakeEventSource {
  static instances: FakeEventSource[] = []
  url: string
  onmessage: ((message: MessageEvent<string>) => void) | null = null

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  close(): void {}

  emit(stage: ProgressEvent['stage'], extra: Partial<ProgressEvent> = {}): void {
    const event: ProgressEvent = {
      stage,
      label: stage,
      stage_percent: 100,
      overall_percent: 100,
      message: '',
      ...extra,
    }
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
    page_count: pages.length,
    aspect: 'landscape',
    title: '',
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

function renderBookPage(state?: unknown): void {
  render(
    <MemoryRouter initialEntries={[{ pathname: '/books/b1', state }]}>
      <Routes>
        <Route path="/books/:id" element={<BookPage />} />
        <Route path="/books/:id/synopsis" element={<p>synopsis screen</p>} />
        <Route path="/books" element={<p>books screen</p>} />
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

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true
  }
})

beforeEach(() => {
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
  it('moves a draft without pages to its synopsis', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({ ...book([]), draft: true })))
    renderBookPage()

    expect(await screen.findByText('synopsis screen')).toBeDefined()
  })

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

  it('shows the synopsis line of each page', async () => {
    const pages = [1, 2, 3].map((index) => ({ ...DONE_PAGE, index }))
    const withSynopsis: Book = { ...book(pages), synopsis: '1. もりへ いく。\n2. かわを わたる。\n3. いえに かえる。' }
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(withSynopsis)))
    renderBookPage()
    await screen.findByRole('heading', { name: 'キツネの絵本' })

    const lines = screen
      .getAllByRole('region', { name: 'あらすじ', hidden: true })
      .map((region) => region.querySelector('p')?.textContent)
    expect(lines).toEqual(['もりへ いく。', 'かわを わたる。', 'いえに かえる。'])
  })

  it('shows no synopsis on a page the synopsis has no line of', async () => {
    const pages = [1, 2, 3].map((index) => ({ ...DONE_PAGE, index }))
    const short: Book = { ...book(pages), synopsis: '1. もりへ いく。\n2. かわを わたる。' }
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(short)))
    renderBookPage()
    await screen.findByRole('heading', { name: 'キツネの絵本' })

    const lines = screen
      .getAllByRole('region', { name: 'あらすじ', hidden: true })
      .map((region) => region.querySelector('p')?.textContent)
    expect(lines).toEqual(['もりへ いく。', 'かわを わたる。'])
  })

  it('shows no synopsis when the book has none', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
    renderBookPage()
    await screen.findByRole('heading', { name: 'キツネの絵本' })

    expect(screen.queryByRole('region', { name: 'あらすじ', hidden: true })).toBeNull()
  })

  it('notes a text over the guide of the age of the book', async () => {
    const baby: Book = { ...book([DONE_PAGE]), age_range: '0-2' }
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(baby)))
    renderBookPage()
    await screen.findByRole('heading', { name: 'キツネの絵本' })

    fireEvent.click(button('本文を編集'))
    // 21 characters: within the 50 of 3-5, over the 20 of 0-2.
    fireEvent.change(screen.getByLabelText('本文'), { target: { value: 'あ'.repeat(21) } })

    expect(
      screen.getByText('0〜2歳の目安の20文字を超えています（いま21文字）。文字入れに失敗する可能性があります'),
    ).toBeDefined()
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

  it('keeps following the job of the book while another page is shown', async () => {
    const pages = [
      { ...PENDING_PAGE, index: 1 },
      { ...PENDING_PAGE, index: 2 },
    ]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage({ jobId: 'j1' })
    await screen.findByText('1 / 2')
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))

    fireEvent.click(button('次へ'))

    expect(shownPage()).toBe('2ページ')
    expect(FakeEventSource.instances).toHaveLength(1)
  })

  it('links to the PDF when every page is done', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2 }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage()

    const link = await screen.findByRole('link', { name: 'PDF で絵本をダウンロード' })
    expect(link.getAttribute('href')).toBe(`${API_BASE}/books/b1/pdf`)
    expect(screen.queryByText('すべてのページができると PDF にできます')).toBeNull()
  })

  it.each(['pending', 'running', 'failed'] as const)('cannot download the PDF while a page is %s', async (status) => {
    const pages = [DONE_PAGE, { ...PENDING_PAGE, index: 2, status }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    renderBookPage()
    await screen.findByText('1 / 2')

    expect(screen.queryByRole('link', { name: 'PDF で絵本をダウンロード' })).toBeNull()
    const download = button('PDF で絵本をダウンロード')
    expect(download.disabled).toBe(true)
    expect(download.getAttribute('aria-describedby')).toBe(
      screen.getByText('すべてのページができると PDF にできます').id,
    )
  })

  it('cannot download the PDF while a page is made again', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2 }]
    const fetchMock = vi.fn<typeof fetch>((_input, init) =>
      Promise.resolve(init?.method === 'POST' ? json({ job_id: 'j1' }, 202) : json(book(pages))),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage()
    await screen.findByRole('link', { name: 'PDF で絵本をダウンロード' })

    const first = screen.getByRole('article', { name: '1ページ' })
    fireEvent.click(within(first).getByRole('button', { name: '絵を作り直す' }))
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))

    expect(screen.queryByRole('link', { name: 'PDF で絵本をダウンロード' })).toBeNull()
    expect(button('PDF で絵本をダウンロード').disabled).toBe(true)
    expect(screen.queryByText('すべてのページができると PDF にできます')).toBeNull()

    FakeEventSource.instances[0].emit('done')

    expect(await screen.findByRole('link', { name: 'PDF で絵本をダウンロード' })).toBeDefined()
  })

  it('puts the PDF download beside the page navigator', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
    renderBookPage()
    const link = await screen.findByRole('link', { name: 'PDF で絵本をダウンロード' })

    const navigator = screen.getByRole('navigation', { name: 'ページ送り' })
    expect(link.parentElement?.parentElement).toBe(navigator.parentElement)
  })

  it('cannot download the PDF of a book without pages', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([]))))
    renderBookPage()
    await screen.findByRole('heading', { name: 'キツネの絵本' })

    expect(button('PDF で絵本をダウンロード').disabled).toBe(true)
  })

  it('has no button to make the next page', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
    renderBookPage()
    await screen.findByText('1 / 1')

    expect(screen.queryByRole('button', { name: '次のページを作る' })).toBeNull()
  })

  it('shows an error when the book cannot be loaded', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({ detail: 'book not found' }, 404)))
    renderBookPage()

    expect((await screen.findByRole('alert')).textContent).toBe(
      '絵本を読み込めませんでした。サーバーの状態を確かめてください',
    )
  })

  it('shows the progress of the book and every page once it is made', async () => {
    const pending = [1, 2, 3].map((index) => ({ ...PENDING_PAGE, index }))
    const done = [1, 2, 3].map((index) => ({ ...DONE_PAGE, index, text: `${index}ページめの おはなし。` }))
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(book(pending)))
      .mockResolvedValueOnce(json(book(done)))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage({ jobId: 'j1' })

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j1/events`)
    FakeEventSource.instances[0].emit('image', {
      label: '絵を描いています（2/3ページ）',
      stage_percent: 50,
      overall_percent: 48,
      page: 2,
      pages: 3,
    })
    expect(screen.getByText('絵を描いています（2/3ページ） 48%')).toBeDefined()
    expect(screen.getByRole('progressbar', { name: '絵を描いています（2/3ページ）' })).toBeDefined()

    FakeEventSource.instances[0].emit('done')

    expect(await screen.findByText('1ページめの おはなし。')).toBeDefined()
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(screen.getByText('1 / 3')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(screen.getAllByRole('article', { hidden: true }).map((a) => a.getAttribute('aria-label'))).toEqual([
      '1ページ',
      '2ページ',
      '3ページ',
    ])
    expect(image().src).toBe(`${API_BASE}/books/b1/files/page_001_text.png?r=1`)
  })

  it('loads the book again when making it fails', async () => {
    const failed: Page = { ...PENDING_PAGE, status: 'failed', failed_stage: 'plan' }
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(book([PENDING_PAGE])))
      .mockResolvedValueOnce(json(book([failed])))
    vi.stubGlobal('fetch', fetchMock)
    renderBookPage({ jobId: 'j1' })
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))

    FakeEventSource.instances[0].emit('failed', { message: 'plan: no usable plan' })

    expect(await screen.findByText('このページはうまく作れませんでした')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('does not follow the job again once the pages are made', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
    renderBookPage({ jobId: 'j1' })

    expect(await screen.findByText(DONE_PAGE.text)).toBeDefined()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('says the page is being made when its job is unknown', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([PENDING_PAGE]))))
    renderBookPage()

    expect(await screen.findByText('このページを作っています')).toBeDefined()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('receives the job of the book from the new book screen', async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input)
      if (init?.method === 'POST' && url.endsWith('/books')) return json(book([]), 201)
      if (init?.method === 'POST' && url.endsWith('/generate')) return json({ job_id: 'j7' }, 202)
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
    fireEvent.click(screen.getByRole('button', { name: 'すぐ絵本を作る' }))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j7/events`)
  })

  describe('stopping and going on', () => {
    const CANCELED_PAGE: Page = { ...PENDING_PAGE, status: 'canceled', failed_stage: 'image' }

    it('loads the book again when its job is stopped and offers to go on', async () => {
      const fetchMock = vi
        .fn<typeof fetch>()
        .mockResolvedValueOnce(json(book([PENDING_PAGE])))
        .mockResolvedValueOnce(new Response(null, { status: 202 }))
        .mockResolvedValueOnce(json(book([CANCELED_PAGE])))
      vi.stubGlobal('fetch', fetchMock)
      renderBookPage({ jobId: 'j1' })
      await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))

      fireEvent.click(button('やめる'))
      await vi.waitFor(() => expect(fetchMock.mock.calls[1][0]).toBe(`${API_BASE}/jobs/j1/cancel`))
      FakeEventSource.instances[0].emit('canceled', { label: 'やめました', message: 'image: ' })

      expect(await screen.findByText('このページは作るのをやめました')).toBeDefined()
      expect(screen.queryByRole('progressbar')).toBeNull()
      expect(button('続きから作る').disabled).toBe(false)
      expect(button('この絵本を削除').disabled).toBe(false)
    })

    it('follows the job of 続きから作る until it ends', async () => {
      const fetchMock = vi
        .fn<typeof fetch>()
        .mockResolvedValueOnce(json(book([CANCELED_PAGE])))
        .mockResolvedValueOnce(json({ job_id: 'j2' }, 202))
        .mockResolvedValueOnce(json(book([DONE_PAGE])))
      vi.stubGlobal('fetch', fetchMock)
      renderBookPage()

      fireEvent.click(await screen.findByRole('button', { name: '続きから作る' }))

      await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
      const [url, init] = fetchMock.mock.calls[1]
      expect(url).toBe(`${API_BASE}/books/b1/resume`)
      expect(init?.method).toBe('POST')
      expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j2/events`)
      expect(screen.queryByRole('button', { name: '続きから作る' })).toBeNull()
      expect(button('この絵本を削除').disabled).toBe(true)
      expect(screen.queryByText('このページは作るのをやめました')).toBeNull()
      expect(screen.getByText('このページを作っています')).toBeDefined()

      FakeEventSource.instances[0].emit('done')

      expect(await screen.findByText(DONE_PAGE.text)).toBeDefined()
      expect(screen.queryByRole('progressbar')).toBeNull()
      expect(button('この絵本を削除').disabled).toBe(false)
    })

    it('says so when 続きから作る is refused', async () => {
      vi.stubGlobal(
        'fetch',
        vi
          .fn<typeof fetch>()
          .mockResolvedValueOnce(json(book([CANCELED_PAGE])))
          .mockResolvedValueOnce(json({ detail: 'book has no page to resume' }, 409)),
      )
      renderBookPage()

      fireEvent.click(await screen.findByRole('button', { name: '続きから作る' }))

      expect((await screen.findByRole('alert')).textContent).toBe(
        '続きを作れませんでした。サーバーの状態を確かめてください',
      )
      expect(button('続きから作る').disabled).toBe(false)
    })

    it('offers nothing to go on with when no page was stopped', async () => {
      vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book([DONE_PAGE]))))
      renderBookPage()

      expect(await screen.findByText(DONE_PAGE.text)).toBeDefined()
      expect(screen.queryByRole('button', { name: '続きから作る' })).toBeNull()
    })
  })

  describe('deleting the book', () => {
    function deleteServer(deleteResponses: Array<() => Response>, pages: Page[] = [DONE_PAGE]) {
      const fetchMock = vi.fn<typeof fetch>((_input, init) => {
        if (init?.method === 'DELETE') {
          const next = deleteResponses.shift()
          return next ? Promise.resolve(next()) : Promise.reject(new TypeError('Failed to fetch'))
        }
        return Promise.resolve(json(book(pages)))
      })
      vi.stubGlobal('fetch', fetchMock)
      return fetchMock
    }

    function deleteCalls(fetchMock: ReturnType<typeof deleteServer>): string[] {
      return fetchMock.mock.calls.filter(([, init]) => init?.method === 'DELETE').map(([input]) => String(input))
    }

    async function openDialog(): Promise<HTMLElement> {
      fireEvent.click(await screen.findByRole('button', { name: 'この絵本を削除' }))
      return screen.getByRole('dialog', { name: '絵本を削除しますか？' })
    }

    function pressEscape(dialog: HTMLElement): void {
      // jsdom does not turn Esc into a cancel event, so fire the one the browser would.
      fireEvent(dialog, new Event('cancel', { cancelable: true }))
    }

    it.each(['pending', 'running'] as const)('cannot delete the book while a page is %s', async (status) => {
      deleteServer([], [DONE_PAGE, { ...PENDING_PAGE, index: 2, status }])
      renderBookPage()
      await screen.findByText('1 / 2')

      expect(button('この絵本を削除').disabled).toBe(true)
    })

    it('can delete a book with a failed page', async () => {
      deleteServer([], [DONE_PAGE, { ...PENDING_PAGE, index: 2, status: 'failed' }])
      renderBookPage()
      await screen.findByText('1 / 2')

      expect(button('この絵本を削除').disabled).toBe(false)
    })

    it('cannot delete the book while a page is made again', async () => {
      const fetchMock = vi.fn<typeof fetch>((_input, init) =>
        Promise.resolve(init?.method === 'POST' ? json({ job_id: 'j1' }, 202) : json(book([DONE_PAGE]))),
      )
      vi.stubGlobal('fetch', fetchMock)
      renderBookPage()
      expect(((await screen.findByRole('button', { name: 'この絵本を削除' })) as HTMLButtonElement).disabled).toBe(
        false,
      )

      fireEvent.click(button('絵を作り直す'))
      await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
      expect(button('この絵本を削除').disabled).toBe(true)

      FakeEventSource.instances[0].emit('done')
      await vi.waitFor(() => expect(button('この絵本を削除').disabled).toBe(false))
    })

    it('asks with the title of the book, with the focus on やめる', async () => {
      vi.stubGlobal(
        'fetch',
        vi.fn<typeof fetch>().mockResolvedValue(json({ ...book([DONE_PAGE]), title: 'コンと どんぐり' })),
      )
      renderBookPage()

      const dialog = await openDialog()

      expect(within(dialog).getByText(/『コンと どんぐり』を削除します。/)).toBeDefined()
      expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'やめる' }))
    })

    it('asks with the request of a book without a title', async () => {
      deleteServer([])
      renderBookPage()

      const dialog = await openDialog()

      expect(within(dialog).getByText(/『キツネの絵本』を削除します。/)).toBeDefined()
    })

    it('closes with やめる without deleting', async () => {
      const fetchMock = deleteServer([])
      renderBookPage()
      const dialog = await openDialog()

      fireEvent.click(within(dialog).getByRole('button', { name: 'やめる' }))

      expect(screen.queryByRole('dialog')).toBeNull()
      expect(deleteCalls(fetchMock)).toEqual([])
    })

    it('closes with Esc without deleting', async () => {
      const fetchMock = deleteServer([])
      renderBookPage()
      const dialog = await openDialog()

      pressEscape(dialog)

      expect(screen.queryByRole('dialog')).toBeNull()
      expect(deleteCalls(fetchMock)).toEqual([])
    })

    it.each([
      ['deleting it', 204],
      ['it is already gone', 404],
    ])('moves to the list of books after %s', async (_name, status) => {
      const fetchMock = deleteServer([() => new Response(null, { status })])
      renderBookPage()
      const dialog = await openDialog()

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      expect(await screen.findByText('books screen')).toBeDefined()
      expect(deleteCalls(fetchMock)).toEqual([`${API_BASE}/books/b1`])
    })

    it.each([
      ['409', () => json({ detail: 'book has a job' }, 409), '作っている途中のページがあるので削除できません'],
      ['500', () => json({}, 500), '絵本を削除できませんでした。サーバーの状態を確かめてください'],
    ])('stays and tells why on %s, then can try again', async (_name, failure, message) => {
      const fetchMock = deleteServer([failure, () => new Response(null, { status: 204 })])
      renderBookPage()
      const dialog = await openDialog()

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      expect((await within(dialog).findByRole('alert')).textContent).toBe(message)
      expect(screen.queryByText('books screen')).toBeNull()
      const retry = within(dialog).getByRole('button', { name: '削除する' }) as HTMLButtonElement
      expect(retry.disabled).toBe(false)

      fireEvent.click(retry)

      expect(await screen.findByText('books screen')).toBeDefined()
      expect(deleteCalls(fetchMock)).toHaveLength(2)
    })

    it('cannot be closed nor pressed while deleting', async () => {
      let finish: (response: Response) => void = () => undefined
      vi.stubGlobal(
        'fetch',
        vi.fn<typeof fetch>((_input, init) =>
          init?.method === 'DELETE'
            ? new Promise<Response>((resolve) => {
                finish = resolve
              })
            : Promise.resolve(json(book([DONE_PAGE]))),
        ),
      )
      renderBookPage()
      const dialog = await openDialog()

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      expect((within(dialog).getByRole('button', { name: '削除する' }) as HTMLButtonElement).disabled).toBe(true)
      expect((within(dialog).getByRole('button', { name: 'やめる' }) as HTMLButtonElement).disabled).toBe(true)
      pressEscape(dialog)
      expect(screen.getByRole('dialog')).toBe(dialog)

      await act(async () => finish(new Response(null, { status: 204 })))
      expect(await screen.findByText('books screen')).toBeDefined()
    })
  })

  describe('changing the title', () => {
    function titleServer(patchResponses: Array<(title: string) => Response>, pages: Page[] = [DONE_PAGE], title = '') {
      const fetchMock = vi.fn<typeof fetch>((_input, init) => {
        if (init?.method === 'PATCH') {
          const next = patchResponses.shift()
          const sent = (JSON.parse(String(init.body)) as { title: string }).title
          return next ? Promise.resolve(next(sent)) : Promise.reject(new TypeError('Failed to fetch'))
        }
        return Promise.resolve(json({ ...book(pages), title }))
      })
      vi.stubGlobal('fetch', fetchMock)
      return fetchMock
    }

    function saved(sent: string): Response {
      return json({ ...book([DONE_PAGE]), title: sent })
    }

    function patchCalls(fetchMock: ReturnType<typeof titleServer>): Array<[string, unknown]> {
      return fetchMock.mock.calls
        .filter(([, init]) => init?.method === 'PATCH')
        .map(([input, init]) => [String(input), JSON.parse(String(init?.body))])
    }

    function titleInput(): HTMLInputElement {
      return screen.getByRole('textbox', { name: '題名' }) as HTMLInputElement
    }

    async function openEditor(): Promise<void> {
      fireEvent.click(await screen.findByRole('button', { name: '題名を変える' }))
    }

    it.each([
      ['保存', () => fireEvent.click(button('保存'))],
      ['Enter', () => fireEvent.submit(titleInput())],
    ])('saves the title with %s and shows it', async (_name, save) => {
      const fetchMock = titleServer([saved], [DONE_PAGE], 'コンと どんぐり')
      renderBookPage()
      await openEditor()
      expect(titleInput().value).toBe('コンと どんぐり')
      expect(document.activeElement).toBe(titleInput())

      fireEvent.change(titleInput(), { target: { value: ' あめの ひの コン ' } })
      save()

      await vi.waitFor(() => expect(screen.queryByRole('textbox', { name: '題名' })).toBeNull())
      expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('あめの ひの コン')
      expect(patchCalls(fetchMock)).toEqual([[`${API_BASE}/books/b1`, { title: 'あめの ひの コン' }]])
    })

    it('shows the request of a book without a title and starts the input from it', async () => {
      titleServer([])
      renderBookPage()
      await openEditor()

      expect(titleInput().value).toBe('キツネの絵本')
      expect(button('保存').disabled).toBe(true)
    })

    it('uses the new title when the book is deleted', async () => {
      titleServer([saved])
      renderBookPage()
      await openEditor()
      fireEvent.change(titleInput(), { target: { value: 'あめの ひ' } })
      fireEvent.click(button('保存'))
      await vi.waitFor(() => expect(screen.queryByRole('textbox', { name: '題名' })).toBeNull())

      fireEvent.click(button('この絵本を削除'))

      expect(within(screen.getByRole('dialog')).getByText(/『あめの ひ』を削除します。/)).toBeDefined()
    })

    it.each([
      ['やめる', () => fireEvent.click(button('やめる'))],
      ['Esc', () => fireEvent.keyDown(titleInput(), { key: 'Escape' })],
    ])('closes with %s without saving', async (_name, cancel) => {
      const fetchMock = titleServer([saved], [DONE_PAGE], 'コンと どんぐり')
      renderBookPage()
      await openEditor()
      fireEvent.change(titleInput(), { target: { value: 'あめの ひ' } })

      cancel()

      expect(screen.queryByRole('textbox', { name: '題名' })).toBeNull()
      expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('コンと どんぐり')
      expect(patchCalls(fetchMock)).toEqual([])
    })

    it.each([
      [
        '409',
        () => json({ detail: 'book is being generated' }, 409),
        '作っている途中のページがあるので題名を変えられません',
      ],
      ['500', () => json({}, 500), '題名を保存できませんでした。サーバーの状態を確かめてください'],
    ])('stays open and tells why on %s, then can try again', async (_name, failure, message) => {
      const fetchMock = titleServer([failure, saved])
      renderBookPage()
      await openEditor()
      fireEvent.change(titleInput(), { target: { value: 'あめの ひ' } })

      fireEvent.click(button('保存'))

      expect((await screen.findByRole('alert')).textContent).toBe(message)
      expect(titleInput().value).toBe('あめの ひ')
      expect(button('保存').disabled).toBe(false)

      fireEvent.click(button('保存'))

      await vi.waitFor(() => expect(screen.queryByRole('textbox', { name: '題名' })).toBeNull())
      expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('あめの ひ')
      expect(patchCalls(fetchMock)).toHaveLength(2)
    })

    it.each(['pending', 'running'] as const)('cannot change the title while a page is %s', async (status) => {
      titleServer([], [DONE_PAGE, { ...PENDING_PAGE, index: 2, status }])
      renderBookPage()
      await screen.findByText('1 / 2')

      expect(button('題名を変える').disabled).toBe(true)
    })

    it('cannot change the title while a page is made again', async () => {
      const fetchMock = vi.fn<typeof fetch>((_input, init) =>
        Promise.resolve(init?.method === 'POST' ? json({ job_id: 'j1' }, 202) : json(book([DONE_PAGE]))),
      )
      vi.stubGlobal('fetch', fetchMock)
      renderBookPage()
      expect(((await screen.findByRole('button', { name: '題名を変える' })) as HTMLButtonElement).disabled).toBe(false)

      fireEvent.click(button('絵を作り直す'))
      await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
      expect(button('題名を変える').disabled).toBe(true)

      FakeEventSource.instances[0].emit('done')
      await vi.waitFor(() => expect(button('題名を変える').disabled).toBe(false))
    })
  })

  it('only shows and turns the pages when read only', async () => {
    const pages = [DONE_PAGE, { ...DONE_PAGE, index: 2 }]
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(book(pages))))
    render(
      <MemoryRouter initialEntries={['/books/b1']}>
        <Routes>
          <Route path="/books/:id" element={<BookPage readOnly />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('1 / 2')).toBeDefined()
    expect(screen.queryByRole('button', { name: '次のページを作る' })).toBeNull()
    expect(screen.queryByRole('button', { name: '本文を編集' })).toBeNull()
    expect(screen.queryByText('PDF で絵本をダウンロード')).toBeNull()
    expect(screen.queryByRole('button', { name: 'この絵本を削除' })).toBeNull()
    expect(screen.queryByRole('button', { name: '題名を変える' })).toBeNull()
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('キツネの絵本')
    fireEvent.click(button('次へ'))
    expect(shownPage()).toBe('2ページ')
  })

  it('does not mention the server when a sample cannot be read', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({}, 404)))
    render(
      <MemoryRouter initialEntries={['/books/b1']}>
        <Routes>
          <Route path="/books/:id" element={<BookPage readOnly />} />
        </Routes>
      </MemoryRouter>,
    )

    expect((await screen.findByRole('alert')).textContent).toBe('絵本を読み込めませんでした')
  })
})
