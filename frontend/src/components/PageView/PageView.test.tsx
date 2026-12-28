import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import PageView from '@/components/PageView/PageView'
import type { AgeRange, Page, ProgressEvent } from '@/types'

class FakeEventSource {
  static instances: FakeEventSource[] = []
  url: string
  closed = false
  onmessage: ((message: MessageEvent<string>) => void) | null = null

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  close(): void {
    this.closed = true
  }

  emit(stage: ProgressEvent['stage'], message = ''): void {
    const event: ProgressEvent = { stage, label: stage, stage_percent: 100, overall_percent: 100, message }
    act(() => {
      this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
    })
  }
}

function lastSource(): FakeEventSource {
  const source = FakeEventSource.instances.at(-1)
  if (!source) throw new Error('no EventSource was opened')
  return source
}

const PAGE: Page = {
  index: 1,
  text: 'きつねが もりを あるきました。',
  reading: 'キツネガ モリヲ アルキマシタ。',
  ruby: [],
  warnings: [],
  image_prompt: 'a fox in a forest',
  image: 'page_001.png',
  image_with_text: 'page_001_text.png',
  narration: true,
  audio: 'page_001.wav',
  tts_engine: 'kokoro',
  status: 'done',
  failed_stage: null,
}

const NO_AUDIO: Page = { ...PAGE, narration: false, audio: null, tts_engine: null }

const PAGE_URL = `${API_BASE}/books/b1/pages/1`
const REGENERATE_URL = `${PAGE_URL}/regenerate`
const DICTIONARY_URL = `${API_BASE}/books/b1/dictionary`

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

type Call = { method: string; url: string; body: unknown }

function fakeServer(jobIds: string[] = ['j1', 'j2']): {
  calls: Call[]
  fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
} {
  const calls: Call[] = []
  const queue = [...jobIds]
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const method = init?.method ?? 'GET'
    const body: unknown = init?.body ? JSON.parse(init.body as string) : null
    calls.push({ method, url: String(input), body })
    if (method === 'PATCH') return json(PAGE)
    if (String(input).endsWith('/dictionary')) return json(method === 'PUT' ? body : [])
    return json({ job_id: queue.shift() }, 202)
  })
  vi.stubGlobal('fetch', fetchMock)
  return { calls, fetchMock }
}

function renderPage(
  page: Page = PAGE,
  onChanged: () => void = vi.fn<() => void>(),
  initialJobId?: string,
  ageRange: AgeRange = '3-5',
) {
  return render(
    <PageView
      bookId="b1"
      page={page}
      ageRange={ageRange}
      revision={3}
      initialJobId={initialJobId}
      onChanged={onChanged}
    />,
  )
}

const SYNOPSIS_URL = `${API_BASE}/books/b1/synopsis/1`

function renderWithSynopsis(line: string, page: Page = PAGE, onChanged: () => void = vi.fn<() => void>()) {
  return render(
    <PageView bookId="b1" page={page} ageRange="3-5" revision={3} synopsisLine={line} onChanged={onChanged} />,
  )
}

function image(): HTMLImageElement {
  return screen.getByRole('img') as HTMLImageElement
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

async function editText(text: string): Promise<void> {
  fireEvent.click(button('本文を編集'))
  fireEvent.change(screen.getByLabelText('本文'), { target: { value: text } })
  fireEvent.click(button('保存'))
  await vi.waitFor(() => expect(screen.queryByRole('button', { name: '保存' })).toBeNull())
}

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true
  }
})

beforeEach(() => {
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('PageView', () => {
  it('shows the picture with the text and switches to the plain picture', () => {
    renderPage()

    expect(image().src).toBe(`${API_BASE}/books/b1/files/page_001_text.png?r=3`)
    expect(image().alt).toBe(PAGE.text)
    expect(screen.getByText(PAGE.text)).toBeDefined()

    fireEvent.click(screen.getByLabelText('文字なしの絵を見る'))
    expect(image().src).toBe(`${API_BASE}/books/b1/files/page_001.png?r=3`)

    fireEvent.click(screen.getByLabelText('文字なしの絵を見る'))
    expect(image().src).toBe(`${API_BASE}/books/b1/files/page_001_text.png?r=3`)
  })

  it('shows the play button only when the page has audio', () => {
    const { unmount } = renderPage()
    expect(button('読み上げを聞く')).toBeDefined()
    expect(document.querySelector('audio')?.getAttribute('src')).toBe(`${API_BASE}/books/b1/files/page_001.wav?r=3`)
    unmount()

    renderPage(NO_AUDIO)
    expect(screen.queryByRole('button', { name: '読み上げを聞く' })).toBeNull()
    expect(document.querySelector('audio')).toBeNull()
  })

  it('offers to make the audio again or to add it', () => {
    const { unmount } = renderPage()
    expect(button('読み上げを作り直す')).toBeDefined()
    expect(screen.queryByRole('button', { name: '読み上げを追加する' })).toBeNull()
    unmount()

    renderPage(NO_AUDIO)
    expect(button('読み上げを追加する')).toBeDefined()
    expect(screen.queryByRole('button', { name: '読み上げを作り直す' })).toBeNull()
  })

  it('lists the words to check', () => {
    renderPage({ ...PAGE, warnings: ['方', '今日'] })

    const list = screen.getByRole('list', { name: '読み方を確認してください' })
    expect(
      within(list)
        .getAllByRole('listitem')
        .map((item) => item.firstChild?.textContent),
    ).toEqual(['方', '今日'])
    expect(button('「方」の読みを直す')).toBeDefined()
    expect(button('「今日」の読みを直す')).toBeDefined()
  })

  it('shows nothing to check without warnings', () => {
    renderPage()

    expect(screen.queryByText('読み方を確認してください')).toBeNull()
  })

  it.each([
    ['絵を作り直す', 'image'],
    ['本文に合わせて絵を作り直す', 'image_prompt'],
    ['文字を入れ直す', 'text'],
    ['読み上げを作り直す', 'audio'],
  ])('%s regenerates %s, follows the job and reloads when done', async (label, target) => {
    const { calls } = fakeServer(['j1'])
    const onChanged = vi.fn<() => void>()
    renderPage(PAGE, onChanged)

    fireEvent.click(button(label))

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`))
    expect(calls).toEqual([{ method: 'POST', url: REGENERATE_URL, body: { target } }])
    expect(screen.queryByRole('button', { name: label })).toBeNull()

    lastSource().emit('done')
    expect(onChanged).toHaveBeenCalledTimes(1)
    expect(button(label)).toBeDefined()
  })

  it('adds the audio to a page without audio', async () => {
    const { calls } = fakeServer(['j1'])
    renderPage(NO_AUDIO)

    fireEvent.click(button('読み上げを追加する'))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(calls).toEqual([{ method: 'POST', url: REGENERATE_URL, body: { target: 'audio' } }])
  })

  it('saves the text, then remakes the text layer and the audio in this order', async () => {
    const { calls } = fakeServer(['j1', 'j2'])
    const callsAtChange: number[] = []
    const onChanged = vi.fn<() => void>(() => callsAtChange.push(calls.length))
    renderPage(PAGE, onChanged)

    await editText('きつねが はしりました。')

    expect(calls).toEqual([
      { method: 'PATCH', url: PAGE_URL, body: { text: 'きつねが はしりました。' } },
      { method: 'POST', url: REGENERATE_URL, body: { target: 'text' } },
      { method: 'POST', url: REGENERATE_URL, body: { target: 'audio' } },
    ])

    // The saved text is loaded again right after PATCH, before any regenerate.
    expect(callsAtChange).toEqual([1])

    expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`)
    lastSource().emit('done')
    expect(onChanged).toHaveBeenCalledTimes(1)
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    lastSource().emit('done')
    expect(onChanged).toHaveBeenCalledTimes(2)
  })

  it('retries a failed job of the saved text with its own target, then goes on to the audio', async () => {
    const { calls } = fakeServer(['j1', 'j2', 'j3'])
    renderPage()
    await editText('きつねが はしりました。')

    lastSource().emit('failed', 'textlayer: boom')
    fireEvent.click(button('もう一度'))

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j3/events`))
    expect(calls.at(-1)).toEqual({ method: 'POST', url: REGENERATE_URL, body: { target: 'text' } })

    lastSource().emit('done')
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    expect(calls.map((call) => call.body)).toEqual([
      { text: 'きつねが はしりました。' },
      { target: 'text' },
      { target: 'audio' },
      { target: 'text' },
    ])
  })

  it('saves the text and remakes only the text layer without audio', async () => {
    const { calls } = fakeServer(['j1'])
    renderPage(NO_AUDIO)

    await editText('きつねが はしりました。')

    expect(calls.map((call) => [call.method, call.body])).toEqual([
      ['PATCH', { text: 'きつねが はしりました。' }],
      ['POST', { target: 'text' }],
    ])
  })

  it('notes a text over the guide of 0-2 and takes the note away within it', () => {
    renderPage(PAGE, vi.fn<() => void>(), undefined, '0-2')
    fireEvent.click(button('本文を編集'))
    const textarea = screen.getByLabelText('本文')

    fireEvent.change(textarea, { target: { value: 'あ'.repeat(21) } })
    expect(
      screen.getByText('0〜2歳の目安の20文字を超えています（いま21文字）。文字入れに失敗する可能性があります'),
    ).toBeDefined()

    fireEvent.change(textarea, { target: { value: 'あ'.repeat(20) } })
    expect(screen.queryByText(/目安の20文字を超えています/)).toBeNull()
    expect(textarea.getAttribute('aria-describedby')).toBeNull()
  })

  it('does not count spaces against the guide of 6-8', () => {
    renderPage(PAGE, vi.fn<() => void>(), undefined, '6-8')
    fireEvent.click(button('本文を編集'))
    const text = 'あいうえお\u3000'.repeat(20)
    expect(text.length).toBe(120)

    fireEvent.change(screen.getByLabelText('本文'), { target: { value: text } })
    expect(screen.queryByText(/目安の100文字を超えています/)).toBeNull()

    fireEvent.change(screen.getByLabelText('本文'), { target: { value: `${text}か` } })
    expect(screen.getByText(/6〜8歳の目安の100文字を超えています（いま101文字）/)).toBeDefined()
  })

  it('points the text box at the note and is not an alert', () => {
    renderPage(PAGE, vi.fn<() => void>(), undefined, '0-2')
    fireEvent.click(button('本文を編集'))
    const textarea = screen.getByLabelText('本文')
    fireEvent.change(textarea, { target: { value: 'あ'.repeat(21) } })

    const id = textarea.getAttribute('aria-describedby')
    expect(id).toBeTruthy()
    const note = document.getElementById(id ?? '')
    expect(note?.textContent).toContain('文字入れに失敗する可能性があります')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('still saves a text over the guide', async () => {
    const { calls } = fakeServer(['j1', 'j2'])
    renderPage(PAGE, vi.fn<() => void>(), undefined, '0-2')
    fireEvent.click(button('本文を編集'))
    const text = 'あ'.repeat(21)
    fireEvent.change(screen.getByLabelText('本文'), { target: { value: text } })

    expect(screen.getByText(/目安の20文字を超えています/)).toBeDefined()
    expect(button('保存').disabled).toBe(false)
    fireEvent.click(button('保存'))

    await vi.waitFor(() => expect(calls[0]).toEqual({ method: 'PATCH', url: PAGE_URL, body: { text } }))
  })

  it('starts the edit from the current text and can cancel it', () => {
    const { fetchMock } = fakeServer()
    renderPage()

    fireEvent.click(button('本文を編集'))
    expect((screen.getByLabelText('本文') as HTMLTextAreaElement).value).toBe(PAGE.text)
    expect(screen.queryByText('本文')).toBeNull()
    expect(button('絵を作り直す').disabled).toBe(true)

    fireEvent.click(button('やめる'))
    expect(screen.queryByLabelText('本文')).toBeNull()
    expect(screen.getByText(PAGE.text)).toBeDefined()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('keeps the edit and calls no regenerate when saving fails', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json({ detail: 'page is being generated' }, 409))
    vi.stubGlobal('fetch', fetchMock)
    const onChanged = vi.fn<() => void>()
    renderPage(PAGE, onChanged)

    fireEvent.click(button('本文を編集'))
    fireEvent.change(screen.getByLabelText('本文'), { target: { value: 'あたらしい' } })
    fireEvent.click(button('保存'))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '保存できませんでした。サーバーの状態を確かめてください',
    )
    expect((screen.getByLabelText('本文') as HTMLTextAreaElement).value).toBe('あたらしい')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(onChanged).not.toHaveBeenCalled()
  })

  it('shows an error when regenerate fails after saving, with the saved text loaded again', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(json(PAGE)).mockResolvedValueOnce(json({}, 500))
    vi.stubGlobal('fetch', fetchMock)
    const onChanged = vi.fn<() => void>()
    renderPage(PAGE, onChanged)

    await editText('あたらしい')

    expect(screen.getByRole('alert').textContent).toBe('作り直せませんでした。サーバーの状態を確かめてください')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(onChanged).toHaveBeenCalledTimes(1)
  })

  it('shows an error and keeps the menu when regenerate fails', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({}, 409)))
    renderPage()

    fireEvent.click(button('絵を作り直す'))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '作り直せませんでした。サーバーの状態を確かめてください',
    )
    expect(button('絵を作り直す').disabled).toBe(false)
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('fixes a reading: book dictionary, then PATCH with the same text, then the text layer and the audio', async () => {
    const { calls } = fakeServer(['j1', 'j2'])
    const onChanged = vi.fn<() => void>()
    renderPage({ ...PAGE, warnings: ['方'] }, onChanged)

    fireEvent.click(button('「方」の読みを直す'))
    const dialog = screen.getByRole('dialog', { name: '読みを直す' })
    expect((within(dialog).getByLabelText('表記') as HTMLInputElement).value).toBe('方')
    fireEvent.change(within(dialog).getByLabelText('読み'), { target: { value: 'かた' } })
    fireEvent.click(within(dialog).getByRole('button', { name: '保存して作り直す' }))

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`))
    expect(calls).toEqual([
      { method: 'GET', url: DICTIONARY_URL, body: null },
      { method: 'PUT', url: DICTIONARY_URL, body: [{ surface: '方', kana: 'かた', note: '' }] },
      { method: 'PATCH', url: PAGE_URL, body: { text: PAGE.text } },
      { method: 'POST', url: REGENERATE_URL, body: { target: 'text' } },
      { method: 'POST', url: REGENERATE_URL, body: { target: 'audio' } },
    ])
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(onChanged).toHaveBeenCalledTimes(1)
  })

  it('fixes a reading of a page without audio and remakes only the text layer', async () => {
    const { calls } = fakeServer(['j1'])
    renderPage({ ...NO_AUDIO, warnings: ['方'] })

    fireEvent.click(button('「方」の読みを直す'))
    fireEvent.change(screen.getByLabelText('読み'), { target: { value: 'ほう' } })
    fireEvent.click(button('保存して作り直す'))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    expect(calls.map((call) => [call.method, call.url])).toEqual([
      ['GET', DICTIONARY_URL],
      ['PUT', DICTIONARY_URL],
      ['PATCH', PAGE_URL],
      ['POST', REGENERATE_URL],
    ])
    expect(calls.at(-1)?.body).toEqual({ target: 'text' })
  })

  it('does not touch the page when fixing a reading is cancelled', () => {
    const { fetchMock } = fakeServer()
    renderPage({ ...PAGE, warnings: ['方'] })

    fireEvent.click(button('「方」の読みを直す'))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'やめる' }))

    expect(screen.queryByRole('dialog')).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('cannot fix a reading while a job runs', () => {
    renderPage({ ...PAGE, warnings: ['方'], status: 'running' }, vi.fn<() => void>(), 'j0')

    expect(button('「方」の読みを直す').disabled).toBe(true)
  })

  it('stops the audio waiting after the text layer when やめる is pressed', async () => {
    const { calls } = fakeServer(['j1', 'j2'])
    const onChanged = vi.fn<() => void>()
    renderPage(PAGE, onChanged)
    await editText('きつねが はしりました。')
    onChanged.mockClear()

    fireEvent.click(button('やめる'))
    await vi.waitFor(() => expect(calls.at(-1)?.url).toBe(`${API_BASE}/jobs/j1/cancel`))
    lastSource().emit('canceled')

    await vi.waitFor(() => expect(calls.at(-1)?.url).toBe(`${API_BASE}/jobs/j2/cancel`))
    expect(FakeEventSource.instances.map((source) => source.url)).toEqual([`${API_BASE}/jobs/j1/events`])
    expect(onChanged).toHaveBeenCalledTimes(1)
    expect(button('絵を作り直す')).toBeDefined()
  })

  it('says the page was stopped and can still be made again', () => {
    renderPage({ ...PAGE, status: 'canceled', failed_stage: 'image' })

    expect(screen.getByText('このページは作るのをやめました')).toBeDefined()
    expect(button('絵を作り直す').disabled).toBe(false)
  })

  it('follows the job that is making the page', () => {
    const onChanged = vi.fn<() => void>()
    renderPage({ ...PAGE, status: 'running', image: null, image_with_text: null, audio: null }, onChanged, 'j0')

    expect(lastSource().url).toBe(`${API_BASE}/jobs/j0/events`)
    expect(screen.getByText('まだ絵がありません')).toBeDefined()
    expect(screen.queryByRole('button', { name: '絵を作り直す' })).toBeNull()

    lastSource().emit('done')
    expect(onChanged).toHaveBeenCalledTimes(1)
  })

  it('shows only the picture, the text and the audio when read only', () => {
    const page: Page = { ...PAGE, warnings: ['方'] }
    render(<PageView bookId="b1" page={page} ageRange="3-5" revision={0} onChanged={vi.fn<() => void>()} readOnly />)

    expect(screen.getByRole('img')).toBeDefined()
    expect(screen.getByText(PAGE.text)).toBeDefined()
    expect(screen.getByRole('button', { name: '読み上げを聞く' })).toBeDefined()
    expect(screen.queryByRole('button', { name: '本文を編集' })).toBeNull()
    expect(screen.queryByText('読み方を確認してください')).toBeNull()
    expect(screen.queryByLabelText('作り直し')).toBeNull()
  })

  it('shows no synopsis when the book has none', () => {
    renderPage()

    expect(screen.queryByRole('region', { name: 'あらすじ' })).toBeNull()
  })

  it('shows the synopsis line of the page', () => {
    renderWithSynopsis('きつねが もりを あるく。')

    const synopsis = screen.getByRole('region', { name: 'あらすじ' })
    expect(within(synopsis).getByText('きつねが もりを あるく。')).toBeDefined()
    expect(button('あらすじを編集').disabled).toBe(false)
  })

  it('saves the synopsis line without making the page again', async () => {
    const calls: Call[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async (input, init) => {
        calls.push({ method: init?.method ?? 'GET', url: String(input), body: JSON.parse(init?.body as string) })
        return json({})
      }),
    )
    const onChanged = vi.fn<() => void>()
    renderWithSynopsis('きつねが もりを あるく。', PAGE, onChanged)

    fireEvent.click(button('あらすじを編集'))
    const field = screen.getByRole('textbox', { name: 'あらすじ' }) as HTMLTextAreaElement
    expect(field.value).toBe('きつねが もりを あるく。')
    fireEvent.change(field, { target: { value: ' きつねが かわへ いく。 ' } })
    fireEvent.click(button('保存'))

    await vi.waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1))
    expect(calls).toEqual([{ method: 'PUT', url: SYNOPSIS_URL, body: { line: 'きつねが かわへ いく。' } }])
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(screen.queryByRole('textbox', { name: 'あらすじ' })).toBeNull()
  })

  it('makes a line break in the synopsis line a space', () => {
    renderWithSynopsis('きつねが もりを あるく。')

    fireEvent.click(button('あらすじを編集'))
    const field = screen.getByRole('textbox', { name: 'あらすじ' }) as HTMLTextAreaElement
    fireEvent.change(field, { target: { value: 'きつねが\nかわへ いく。' } })

    expect(field.value).toBe('きつねが かわへ いく。')
  })

  it('cannot save an empty or unchanged synopsis line', () => {
    renderWithSynopsis('きつねが もりを あるく。')

    fireEvent.click(button('あらすじを編集'))
    expect(button('保存').disabled).toBe(true)
    fireEvent.change(screen.getByRole('textbox', { name: 'あらすじ' }), { target: { value: ' 　' } })
    expect(button('保存').disabled).toBe(true)
  })

  it('tells why the synopsis line was not saved while a page is being made', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => json({ detail: 'book is being generated' }, 409)),
    )
    const onChanged = vi.fn<() => void>()
    renderWithSynopsis('きつねが もりを あるく。', PAGE, onChanged)

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(screen.getByRole('textbox', { name: 'あらすじ' }), { target: { value: 'かわへ いく。' } })
    fireEvent.click(button('保存'))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '作っている途中のページがあるのであらすじを変えられません',
    )
    expect(onChanged).not.toHaveBeenCalled()
    expect((screen.getByRole('textbox', { name: 'あらすじ' }) as HTMLTextAreaElement).value).toBe('かわへ いく。')
  })

  it('cannot edit the synopsis line while the page is being made', () => {
    render(
      <PageView
        bookId="b1"
        page={{ ...PAGE, status: 'running' }}
        ageRange="3-5"
        revision={3}
        synopsisLine="きつねが もりを あるく。"
        initialJobId="first"
        onChanged={vi.fn<() => void>()}
      />,
    )

    expect(button('あらすじを編集').disabled).toBe(true)
  })

  it('shows the synopsis line without the edit button on a sample book', () => {
    render(
      <PageView
        bookId="b1"
        page={PAGE}
        ageRange="3-5"
        revision={3}
        synopsisLine="きつねが もりを あるく。"
        onChanged={vi.fn<() => void>()}
        readOnly
      />,
    )

    expect(screen.getByText('きつねが もりを あるく。')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'あらすじを編集' })).toBeNull()
  })

  it('makes the page again from its text after asking', async () => {
    const { calls } = fakeServer(['j1'])
    const confirm = vi.fn<(message?: string) => boolean>(() => true)
    vi.stubGlobal('confirm', confirm)
    renderPage()

    fireEvent.click(button('あらすじに沿って本文から作り直す'))

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`))
    expect(confirm).toHaveBeenCalledExactlyOnceWith(
      'あらすじに沿って、このページを本文から作り直します。いまの本文は書き換わります。よろしいですか？',
    )
    expect(calls).toEqual([{ method: 'POST', url: REGENERATE_URL, body: { target: 'all' } }])
  })

  it('does not make the page again from its text when it is not confirmed', () => {
    const { calls } = fakeServer(['j1'])
    vi.stubGlobal(
      'confirm',
      vi.fn<(message?: string) => boolean>(() => false),
    )
    renderPage()

    fireEvent.click(button('あらすじに沿って本文から作り直す'))

    expect(calls).toEqual([])
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('cannot make the page again while the synopsis line is being edited', () => {
    renderWithSynopsis('きつねが もりを あるく。')
    const menu = (): HTMLButtonElement[] =>
      within(screen.getByRole('list', { name: '作り直し' })).getAllByRole('button') as HTMLButtonElement[]

    fireEvent.click(button('あらすじを編集'))
    expect(menu().every((item) => item.disabled)).toBe(true)

    fireEvent.click(button('やめる'))
    expect(menu().every((item) => !item.disabled)).toBe(true)
  })

  it('makes a page without text again from its story without asking', async () => {
    const { calls } = fakeServer(['j1'])
    const confirm = vi.fn<(message?: string) => boolean>(() => false)
    vi.stubGlobal('confirm', confirm)
    renderPage({ ...PAGE, text: ' ', status: 'failed', failed_stage: 'story' })

    fireEvent.click(button('あらすじに沿って本文から作り直す'))

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`))
    expect(confirm).not.toHaveBeenCalled()
    expect(calls).toEqual([{ method: 'POST', url: REGENERATE_URL, body: { target: 'all' } }])
  })
})
