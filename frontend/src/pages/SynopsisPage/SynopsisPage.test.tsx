import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import SynopsisPage from '@/pages/SynopsisPage/SynopsisPage'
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

function draft(overrides: Partial<Book> = {}): Book {
  return {
    id: 'b1',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    page_count: 3,
    aspect: 'landscape',
    title: '',
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: true,
    created_at: '2026-12-21T00:00:00Z',
    pages: [],
    ...overrides,
  }
}

const PLANNED = draft({
  title: 'コンと どんぐり',
  character_sheet: 'コン: a small orange fox',
  synopsis: '1. コンが もりに いく。\n2. どんぐりを みつける。\n3. いえに かえる。',
})

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function BookScreen() {
  const location = useLocation()
  return <p>book screen {JSON.stringify(location.state)}</p>
}

function renderPage(state?: unknown): void {
  render(
    <MemoryRouter initialEntries={[{ pathname: '/books/b1/synopsis', state }]}>
      <Routes>
        <Route path="/books/:id/synopsis" element={<SynopsisPage />} />
        <Route path="/books/:id" element={<BookScreen />} />
      </Routes>
    </MemoryRouter>,
  )
}

function input(label: string): HTMLInputElement {
  return screen.getByLabelText(label) as HTMLInputElement
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

function calls(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>): [string, string][] {
  return fetchMock.mock.calls.map(([url, init]) => [init?.method ?? 'GET', String(url)])
}

beforeEach(() => {
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('SynopsisPage', () => {
  it('shows the title, the name and one synopsis line for each page', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(PLANNED)))
    renderPage()

    expect(await screen.findByRole('heading', { name: 'あらすじの確認' })).toBeDefined()
    expect(screen.getByText('「キツネの絵本」の絵本（3ページ）')).toBeDefined()
    expect(input('題名').value).toBe('コンと どんぐり')
    expect(input('主人公の名前').value).toBe('コン')
    expect([1, 2, 3].map((i) => input(`${i}ページ目`).value)).toEqual([
      'コンが もりに いく。',
      'どんぐりを みつける。',
      'いえに かえる。',
    ])
    expect(button('この内容で絵本を作る').disabled).toBe(false)
    expect(button('あらすじを作り直す')).toBeDefined()
  })

  it('opens empty lines for a synopsis written by hand, without a button to make it', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(draft({ request_text: '' }))))
    renderPage()

    expect(await screen.findByText('あらすじを自分で書く絵本（3ページ）')).toBeDefined()
    expect([1, 2, 3].map((i) => input(`${i}ページ目`).value)).toEqual(['', '', ''])
    expect(button('この内容で絵本を作る').disabled).toBe(true)
    expect(screen.getByText('すべてのページのあらすじを書くと、絵本を作れます。')).toBeDefined()
    expect(screen.queryByRole('button', { name: /あらすじを作/ })).toBeNull()

    fireEvent.change(input('1ページ目'), { target: { value: 'a' } })
    fireEvent.change(input('2ページ目'), { target: { value: 'b' } })
    expect(button('この内容で絵本を作る').disabled).toBe(true)
    fireEvent.change(input('3ページ目'), { target: { value: 'c' } })
    expect(button('この内容で絵本を作る').disabled).toBe(false)
  })

  it('saves what is typed', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(json(PLANNED)).mockResolvedValueOnce(json(PLANNED))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.change(await screen.findByLabelText('題名'), { target: { value: '森の花' } })
    fireEvent.change(input('主人公の名前'), { target: { value: '' } })
    fireEvent.change(input('2ページ目'), { target: { value: '花を見つけた。' } })
    fireEvent.click(button('保存'))

    expect(await screen.findByText('保存しました')).toBeDefined()
    const [url, init] = fetchMock.mock.calls[1]
    expect([init?.method, url]).toEqual(['PUT', `${API_BASE}/books/b1/plan`])
    expect(JSON.parse(init?.body as string)).toEqual({
      title: '森の花',
      character_name: '',
      synopsis: ['コンが もりに いく。', '花を見つけた。', 'いえに かえる。'],
    })
  })

  it('saves a pasted line break as a space', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(json(PLANNED)).mockResolvedValueOnce(json(PLANNED))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    // A paste reaches the textarea as one change with the pasted text.
    fireEvent.change(await screen.findByLabelText('2ページ目'), { target: { value: '花を\n見つけた。\r\nおわり' } })
    expect(input('2ページ目').value).toBe('花を 見つけた。 おわり')
    fireEvent.click(button('保存'))

    expect(await screen.findByText('保存しました')).toBeDefined()
    const body = JSON.parse(fetchMock.mock.calls[1][1]?.body as string) as { synopsis: string[] }
    expect(body.synopsis).toEqual(['コンが もりに いく。', '花を 見つけた。 おわり', 'いえに かえる。'])
    expect(body.synopsis.some((line) => /[\r\n]/.test(line))).toBe(false)
  })

  it('keeps the caret where a line break is typed in the middle of a line', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(PLANNED)))
    renderPage()

    const field = (await screen.findByLabelText('1ページ目')) as HTMLTextAreaElement
    // Enter after 「コンが」 in 「コンが もりに いく。」.
    fireEvent.change(field, { target: { value: 'コンが\n もりに いく。', selectionStart: 4, selectionEnd: 4 } })

    expect(field.value).toBe('コンが  もりに いく。')
    expect([field.selectionStart, field.selectionEnd]).toEqual([4, 4])
  })

  it('does not save a name with ":"', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(PLANNED))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.change(await screen.findByLabelText('主人公の名前'), { target: { value: 'A: B' } })

    expect(screen.getByRole('alert').textContent).toBe('主人公の名前に「:」は使えません')
    expect(button('保存').disabled).toBe(true)
    expect(button('この内容で絵本を作る').disabled).toBe(true)
    fireEvent.submit(input('題名').form as HTMLFormElement)
    expect(calls(fetchMock).filter(([method]) => method === 'PUT')).toEqual([])

    fireEvent.change(input('主人公の名前'), { target: { value: 'A：B' } })
    expect(screen.queryByRole('alert')).toBeNull()
    expect(button('保存').disabled).toBe(false)
  })

  it('saves, makes the pages and moves to the book screen with the job', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json({ job_id: 'j2' }, 202))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: 'この内容で絵本を作る' }))

    expect(await screen.findByText('book screen {"jobId":"j2"}')).toBeDefined()
    expect(calls(fetchMock).slice(1)).toEqual([
      ['PUT', `${API_BASE}/books/b1/plan`],
      ['POST', `${API_BASE}/books/b1/generate`],
    ])
  })

  it('stays and shows an error when making the pages fails', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json({}, 500))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: 'この内容で絵本を作る' }))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '絵本を作れませんでした。サーバーの状態を確かめてください',
    )
    expect(button('この内容で絵本を作る').disabled).toBe(false)
  })

  it('tells to wait and follows the job when the synopsis is being made', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json({}, 409))
      .mockResolvedValueOnce(json({ ...PLANNED, plan_job_id: 'j9' }))
      .mockResolvedValueOnce(json(PLANNED))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: '保存' }))

    expect((await screen.findByRole('alert')).textContent).toBe(
      'あらすじを作っている途中です。終わってから、もう一度ためしてください',
    )
    await vi.waitFor(() =>
      expect(FakeEventSource.instances.map((source) => source.url)).toEqual([`${API_BASE}/jobs/j9/events`]),
    )

    FakeEventSource.instances[0].emit('done')
    await vi.waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(input('題名').matches(':disabled')).toBe(false)
  })

  it('moves to the book screen when the book was made from another tab', async () => {
    const page: Page = {
      index: 1,
      text: '',
      reading: '',
      ruby: [],
      warnings: [],
      image_prompt: '',
      image: null,
      image_with_text: null,
      narration: true,
      audio: null,
      tts_engine: null,
      status: 'pending',
      failed_stage: null,
    }
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json({}, 409))
      .mockResolvedValueOnce(json({ ...PLANNED, draft: false, pages: [page] }))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: '保存' }))

    expect(await screen.findByText(/^book screen/)).toBeDefined()
  })

  it('follows the job from the new book screen and shows the plan when it is done', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(json(draft())).mockResolvedValueOnce(json(PLANNED))
    vi.stubGlobal('fetch', fetchMock)
    renderPage({ jobId: 'j1' })

    await screen.findByLabelText('題名')
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j1/events`)
    expect(input('題名').matches(':disabled')).toBe(true)
    expect(button('この内容で絵本を作る').disabled).toBe(true)

    FakeEventSource.instances[0].emit('done')

    await vi.waitFor(() => expect(input('題名').value).toBe('コンと どんぐり'))
    expect(input('題名').matches(':disabled')).toBe(false)
    expect(screen.queryByRole('button', { name: 'やめる' })).toBeNull()
  })

  it('follows the job the server tells after a reload', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(draft({ plan_job_id: 'j2' })))
      .mockResolvedValueOnce(json({ ...PLANNED, plan_job_id: null }))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()

    await screen.findByLabelText('題名')
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j2/events`)
    expect(input('題名').matches(':disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'やめる' })).toBeDefined()

    FakeEventSource.instances[0].emit('done')

    await vi.waitFor(() => expect(input('題名').value).toBe('コンと どんぐり'))
    expect(input('題名').matches(':disabled')).toBe(false)
    expect(FakeEventSource.instances).toHaveLength(1)
  })

  it('follows the job from the new book screen once when the server tells it too', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(draft({ plan_job_id: 'j1' }))))
    renderPage({ jobId: 'j1' })

    await screen.findByLabelText('題名')
    expect(FakeEventSource.instances.map((source) => source.url)).toEqual([`${API_BASE}/jobs/j1/events`])
  })

  it('keeps the fields when making the synopsis is stopped', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(PLANNED)))
    renderPage({ jobId: 'j1' })

    await screen.findByLabelText('題名')
    FakeEventSource.instances[0].emit('canceled', { label: 'やめました' })

    expect(await screen.findByText('やめました')).toBeDefined()
    expect(input('題名').matches(':disabled')).toBe(false)
    expect(input('題名').value).toBe('コンと どんぐり')
  })

  it('makes the synopsis again only after it is confirmed', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(PLANNED))
      .mockResolvedValueOnce(json({ job_id: 'j3' }, 202))
    vi.stubGlobal('fetch', fetchMock)
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: 'あらすじを作り直す' }))
    expect(fetchMock).toHaveBeenCalledTimes(1)

    fireEvent.click(button('あらすじを作り直す'))
    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(calls(fetchMock)[1]).toEqual(['POST', `${API_BASE}/books/b1/plan`])
    expect(FakeEventSource.instances[0].url).toBe(`${API_BASE}/jobs/j3/events`)
  })

  it('makes the synopsis without asking when nothing is typed yet', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(draft()))
      .mockResolvedValueOnce(json({ job_id: 'j3' }, 202))
    vi.stubGlobal('fetch', fetchMock)
    const confirm = vi.spyOn(window, 'confirm')
    renderPage()

    fireEvent.click(await screen.findByRole('button', { name: 'あらすじを作る' }))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(confirm).not.toHaveBeenCalled()
  })

  it('does not save a line longer than 100 characters', async () => {
    const long = draft({ synopsis: `1. ${'あ'.repeat(101)}\n2. b\n3. c` })
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(long)))
    renderPage()

    expect((await screen.findByRole('alert')).textContent).toBe(
      '題名は40文字、名前は20文字、あらすじは1ページ100文字までにしてください',
    )
    expect(button('保存').disabled).toBe(true)
    expect(button('この内容で絵本を作る').disabled).toBe(true)
  })

  it('moves to the book screen when the book is not a draft', async () => {
    const page: Page = {
      index: 1,
      text: '',
      reading: '',
      ruby: [],
      warnings: [],
      image_prompt: '',
      image: null,
      image_with_text: null,
      narration: true,
      audio: null,
      tts_engine: null,
      status: 'pending',
      failed_stage: null,
    }
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json(draft({ draft: false, pages: [page] }))))
    renderPage()

    expect(await screen.findByText('book screen null')).toBeDefined()
  })
})
