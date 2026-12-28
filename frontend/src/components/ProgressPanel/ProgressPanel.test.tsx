import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import ProgressPanel from '@/components/ProgressPanel/ProgressPanel'
import type { ProgressEvent } from '@/types'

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

  emit(event: Partial<ProgressEvent> & Pick<ProgressEvent, 'stage' | 'label'>): void {
    const full: ProgressEvent = { stage_percent: 0, overall_percent: 0, message: '', ...event }
    act(() => {
      this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(full) }))
    })
  }
}

function lastSource(): FakeEventSource {
  const source = FakeEventSource.instances.at(-1)
  if (!source) throw new Error('no EventSource was opened')
  return source
}

function bar(): HTMLProgressElement {
  return screen.getByRole('progressbar') as HTMLProgressElement
}

function panel(jobId: string, onDone: () => void): React.JSX.Element {
  return <ProgressPanel bookId="b1" pageIndex={1} jobId={jobId} onDone={onDone} />
}

function renderPanel(onDone: () => void = vi.fn<() => void>()): (jobId: string) => void {
  const { rerender } = render(panel('j1', onDone))
  return (jobId: string) => rerender(panel(jobId, onDone))
}

function jobResponse(jobId: string): Response {
  return new Response(JSON.stringify({ job_id: jobId }), { status: 202 })
}

function retryButton(): HTMLButtonElement {
  return screen.getByRole('button', { name: 'もう一度' }) as HTMLButtonElement
}

beforeEach(() => {
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('ProgressPanel', () => {
  it('opens the events of the job', () => {
    renderPanel()

    expect(lastSource().url).toBe(`${API_BASE}/jobs/j1/events`)
    expect(screen.getByText('準備しています 0%')).toBeDefined()
    expect(bar().getAttribute('value')).toBe('0')
  })

  it('shows the label, the overall percent and the bar of each event', () => {
    renderPanel()
    const source = lastSource()

    source.emit({ stage: 'story', label: 'おはなしを考えています', stage_percent: 50, overall_percent: 5 })
    expect(screen.getByText('おはなしを考えています 5%')).toBeDefined()
    expect(bar().value).toBe(5)

    source.emit({ stage: 'image', label: '絵を描いています', stage_percent: 75, overall_percent: 56 })
    expect(screen.getByText('絵を描いています 56%')).toBeDefined()
    expect(bar().value).toBe(56)
    expect(bar().max).toBe(100)
  })

  it('keeps the percent and moves the bar without a value while loading a model', () => {
    renderPanel()
    const source = lastSource()

    source.emit({ stage: 'reading', label: '読み方を確認しています', stage_percent: 100, overall_percent: 15 })
    source.emit({ stage: 'loading', label: '絵のモデルを準備しています', overall_percent: 15 })

    expect(screen.getByText('絵のモデルを準備しています 15%')).toBeDefined()
    expect(bar().hasAttribute('value')).toBe(false)

    source.emit({ stage: 'image', label: '絵を描いています', stage_percent: 25, overall_percent: 28 })
    expect(bar().value).toBe(28)
  })

  it('calls onDone and closes the stream when done arrives', () => {
    const onDone = vi.fn<() => void>()
    renderPanel(onDone)
    const source = lastSource()

    source.emit({ stage: 'tts', label: '読み上げを録音しています', stage_percent: 50, overall_percent: 87 })
    expect(onDone).not.toHaveBeenCalled()
    expect(source.closed).toBe(false)

    source.emit({ stage: 'done', label: 'できあがりました', stage_percent: 100, overall_percent: 100 })
    expect(onDone).toHaveBeenCalledTimes(1)
    expect(source.closed).toBe(true)
  })

  it('has no やめる once the job is done', () => {
    renderPanel()
    const source = lastSource()
    expect(screen.getByRole('button', { name: 'やめる' })).toBeDefined()

    source.emit({ stage: 'done', label: 'できあがりました', stage_percent: 100, overall_percent: 100 })

    expect(screen.queryByRole('button', { name: 'やめる' })).toBeNull()
  })

  it.each([
    ['story', 'おはなし作りで止まりました'],
    ['reading', '読み方の確認で止まりました'],
    ['scene', '絵の場面作りで止まりました'],
    ['image', '絵を描くところで止まりました'],
    ['textlayer', '文字入れで止まりました'],
    ['tts', '読み上げの録音で止まりました'],
  ])('shows where it stopped when %s failed', (stage, text) => {
    const onDone = vi.fn<() => void>()
    renderPanel(onDone)
    const source = lastSource()

    source.emit({ stage: 'failed', label: 'うまく作れませんでした', overall_percent: 40, message: `${stage}: boom` })

    expect(screen.getByText(text)).toBeDefined()
    expect(screen.getByRole('button', { name: 'もう一度' })).toBeDefined()
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(source.closed).toBe(true)
    expect(onDone).not.toHaveBeenCalled()
  })

  it('shows the label when the failed stage is unknown', () => {
    renderPanel()

    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'something broke' })

    expect(screen.getByText('うまく作れませんでした')).toBeDefined()
    expect(screen.getByRole('button', { name: 'もう一度' })).toBeDefined()
  })

  it('shows the label when the message names an Object.prototype key', () => {
    renderPanel()

    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'constructor: boom' })

    expect(screen.getByText('うまく作れませんでした')).toBeDefined()
    expect(retryButton()).toBeDefined()
  })

  it('regenerates the whole page and follows the new job on もう一度', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify({ job_id: 'j2' }), { status: 202 }))
    vi.stubGlobal('fetch', fetchMock)
    const onDone = vi.fn<() => void>()
    renderPanel(onDone)
    const first = lastSource()
    first.emit({ stage: 'failed', label: 'うまく作れませんでした', overall_percent: 40, message: 'image: boom' })

    fireEvent.click(screen.getByRole('button', { name: 'もう一度' }))

    await vi.waitFor(() => expect(FakeEventSource.instances).toHaveLength(2))
    expect(screen.getByText('準備しています 0%')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${API_BASE}/books/b1/pages/1/regenerate`)
    expect(init?.method).toBe('POST')
    expect(JSON.parse(init?.body as string)).toEqual({ target: 'all' })

    const second = lastSource()
    expect(second).not.toBe(first)
    expect(second.url).toBe(`${API_BASE}/jobs/j2/events`)

    second.emit({ stage: 'image', label: '絵を描いています', stage_percent: 0, overall_percent: 15 })
    expect(screen.getByText('絵を描いています 15%')).toBeDefined()
    second.emit({ stage: 'done', label: 'できあがりました', stage_percent: 100, overall_percent: 100 })
    expect(onDone).toHaveBeenCalledTimes(1)
  })

  it.each(['image', 'text', 'audio'] as const)(
    'regenerates %s on もう一度 when retryTarget is given',
    async (target) => {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jobResponse('j2'))
      vi.stubGlobal('fetch', fetchMock)
      render(<ProgressPanel bookId="b1" pageIndex={1} jobId="j1" onDone={vi.fn<() => void>()} retryTarget={target} />)
      lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'tts: boom' })

      fireEvent.click(retryButton())

      await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
      const [url, init] = fetchMock.mock.calls[0]
      expect(url).toBe(`${API_BASE}/books/b1/pages/1/regenerate`)
      expect(JSON.parse(init?.body as string)).toEqual({ target })
    },
  )

  it('regenerates all on もう一度 without retryTarget', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jobResponse('j2'))
    vi.stubGlobal('fetch', fetchMock)
    renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'tts: boom' })

    fireEvent.click(retryButton())

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({ target: 'all' })
  })

  it('shows an error and keeps the button when regenerate fails', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response('{}', { status: 409 }))
    vi.stubGlobal('fetch', fetchMock)
    renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'tts: boom' })

    fireEvent.click(screen.getByRole('button', { name: 'もう一度' }))

    expect((await screen.findByRole('alert')).textContent).toBe(
      'やり直せませんでした。サーバーの状態を確かめてください',
    )
    expect(screen.getByText('読み上げの録音で止まりました')).toBeDefined()
    const button = screen.getByRole('button', { name: 'もう一度' }) as HTMLButtonElement
    expect(button.disabled).toBe(false)
    expect(FakeEventSource.instances).toHaveLength(1)
  })

  it('regenerates again when the retried job also fails', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jobResponse('j2'))
      .mockResolvedValueOnce(jobResponse('j3'))
    vi.stubGlobal('fetch', fetchMock)
    renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'image: boom' })

    fireEvent.click(retryButton())
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'tts: boom' })
    expect(screen.getByText('読み上げの録音で止まりました')).toBeDefined()

    fireEvent.click(retryButton())
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j3/events`))

    expect(fetchMock).toHaveBeenCalledTimes(2)
    for (const [url, init] of fetchMock.mock.calls) {
      expect(url).toBe(`${API_BASE}/books/b1/pages/1/regenerate`)
      expect(JSON.parse(init?.body as string)).toEqual({ target: 'all' })
    }
    expect(FakeEventSource.instances.map((source) => source.closed)).toEqual([true, true, false])
  })

  it('follows a new jobId from the parent while following a retried job', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(jobResponse('j2')))
    const rerenderWith = renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'image: boom' })
    fireEvent.click(retryButton())
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    const retried = lastSource()
    retried.emit({ stage: 'image', label: '絵を描いています', stage_percent: 25, overall_percent: 28 })

    rerenderWith('j9')

    expect(lastSource().url).toBe(`${API_BASE}/jobs/j9/events`)
    expect(retried.closed).toBe(true)
    expect(screen.getByText('準備しています 0%')).toBeDefined()
    lastSource().emit({ stage: 'story', label: 'おはなしを考えています', stage_percent: 50, overall_percent: 5 })
    expect(screen.getByText('おはなしを考えています 5%')).toBeDefined()
    expect(FakeEventSource.instances.map((source) => source.url)).toEqual([
      `${API_BASE}/jobs/j1/events`,
      `${API_BASE}/jobs/j2/events`,
      `${API_BASE}/jobs/j9/events`,
    ])
  })

  it('disables もう一度 until regenerate answers, then shows the progress', async () => {
    let answer: (response: Response) => void = () => undefined
    const pending = new Promise<Response>((resolve) => {
      answer = resolve
    })
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockReturnValue(pending))
    renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'image: boom' })

    fireEvent.click(retryButton())

    await vi.waitFor(() => expect(retryButton().disabled).toBe(true))
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(FakeEventSource.instances).toHaveLength(1)

    await act(async () => {
      answer(jobResponse('j2'))
    })

    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    expect(screen.getByText('準備しています 0%')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'もう一度' })).toBeNull()
  })

  it('closes the stream when unmounted', () => {
    renderPanel()
    const source = lastSource()

    cleanup()

    expect(source.closed).toBe(true)
  })

  it('shows the stage and the page of the job that makes every page of a book', () => {
    render(<ProgressPanel bookId="b1" jobId="j1" onDone={vi.fn<() => void>()} />)

    lastSource().emit({
      stage: 'image',
      label: '絵を描いています（2/5ページ）',
      overall_percent: 48,
      page: 2,
      pages: 5,
    })

    expect(screen.getByText('絵を描いています（2/5ページ） 48%')).toBeDefined()
    expect(bar().getAttribute('value')).toBe('48')
  })

  it('has no もう一度 without a page and tells when the job fails', () => {
    const onFailed = vi.fn<() => void>()
    render(<ProgressPanel bookId="b1" jobId="j1" onDone={vi.fn<() => void>()} onFailed={onFailed} />)

    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'plan: no usable plan' })

    expect(screen.getByText('主人公作りで止まりました')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'もう一度' })).toBeNull()
    expect(onFailed).toHaveBeenCalledTimes(1)
  })

  it('cancels the job on やめる and shows that it stopped when canceled arrives', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 202 }))
    vi.stubGlobal('fetch', fetchMock)
    const onDone = vi.fn<() => void>()
    const onCanceled = vi.fn<() => void>()
    render(<ProgressPanel bookId="b1" jobId="j1" onDone={onDone} onCanceled={onCanceled} />)
    const source = lastSource()
    source.emit({ stage: 'image', label: '絵を描いています', stage_percent: 50, overall_percent: 40 })

    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))

    const button = await screen.findByRole('button', { name: 'やめています' })
    expect((button as HTMLButtonElement).disabled).toBe(true)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${API_BASE}/jobs/j1/cancel`)
    expect(init?.method).toBe('POST')
    expect(onCanceled).not.toHaveBeenCalled()

    source.emit({ stage: 'canceled', label: 'やめました', overall_percent: 40, message: 'image: ' })

    expect(screen.getByText('やめました')).toBeDefined()
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
    expect(source.closed).toBe(true)
    expect(onCanceled).toHaveBeenCalledTimes(1)
    expect(onDone).not.toHaveBeenCalled()
  })

  it('lets やめる be pressed again when the server does not cancel', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 500 })))
    renderPanel()

    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))

    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      'やめられませんでした。サーバーの状態を確かめてください',
    )
    expect((screen.getByRole('button', { name: 'やめる' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('can stop the job of もう一度 too', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jobResponse('j2'))
    vi.stubGlobal('fetch', fetchMock)
    renderPanel()
    lastSource().emit({ stage: 'failed', label: 'うまく作れませんでした', message: 'image: boom' })
    fireEvent.click(retryButton())
    await vi.waitFor(() => expect(lastSource().url).toBe(`${API_BASE}/jobs/j2/events`))
    fetchMock.mockResolvedValue(new Response(null, { status: 202 }))

    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))

    await vi.waitFor(() => expect(fetchMock.mock.calls[1][0]).toBe(`${API_BASE}/jobs/j2/cancel`))
  })
})
