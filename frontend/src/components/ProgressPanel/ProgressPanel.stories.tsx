import type { Meta, StoryObj } from '@storybook/react-vite'
import { fn } from 'storybook/test'
import ProgressPanel from '@/components/ProgressPanel/ProgressPanel'
import type { ProgressEvent, ProgressStage } from '@/types'

function setGlobal(name: 'EventSource' | 'fetch', value: unknown): void {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true })
}

function fakeServer(jobs: Record<string, ProgressEvent[]>, stepMs: number, retryJobId = 'retry') {
  return () => {
    const originalEventSource = globalThis.EventSource
    const originalFetch = globalThis.fetch

    class FakeEventSource {
      onmessage: ((message: MessageEvent<string>) => void) | null = null
      private timers: ReturnType<typeof setTimeout>[] = []

      constructor(url: string) {
        const jobId = decodeURIComponent(url.split('/jobs/')[1]?.split('/')[0] ?? '')
        ;(jobs[jobId] ?? []).forEach((event, i) => {
          const send = (): void => this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
          this.timers.push(setTimeout(send, stepMs * i))
        })
      }

      close(): void {
        this.timers.forEach(clearTimeout)
      }
    }

    setGlobal('EventSource', FakeEventSource)
    setGlobal('fetch', async () => new Response(JSON.stringify({ job_id: retryJobId }), { status: 202 }))
    return () => {
      setGlobal('EventSource', originalEventSource)
      setGlobal('fetch', originalFetch)
    }
  }
}

function event(stage: ProgressStage, label: string, overall: number, stagePercent = 0, message = ''): ProgressEvent {
  return { stage, label, stage_percent: stagePercent, overall_percent: overall, message }
}

const STORY = 'おはなしを考えています'
const READING = '読み方を確認しています'
const IMAGE = '絵を描いています'
const TEXTLAYER = '文字を入れています'
const TTS = '読み上げを録音しています'

const WHOLE_PAGE: ProgressEvent[] = [
  event('loading', 'おはなしのモデルを準備しています', 0),
  event('story', STORY, 0, 0),
  event('story', STORY, 5, 50),
  event('story', STORY, 10, 100),
  event('reading', READING, 10, 0),
  event('reading', READING, 15, 100),
  event('loading', '絵のモデルを準備しています', 15),
  event('loading', '絵のモデルを準備しています', 15),
  event('image', IMAGE, 15, 0),
  event('image', IMAGE, 28, 25),
  event('image', IMAGE, 42, 50),
  event('image', IMAGE, 56, 75),
  event('image', IMAGE, 70, 100),
  event('textlayer', TEXTLAYER, 70, 0),
  event('textlayer', TEXTLAYER, 75, 100),
  event('loading', '声のモデルを準備しています', 75),
  event('tts', TTS, 75, 0),
  event('tts', TTS, 83, 33),
  event('tts', TTS, 91, 66),
  event('tts', TTS, 100, 100),
  event('done', 'できあがりました', 100, 100),
]

const FAILED_AT_IMAGE: ProgressEvent[] = [
  event('story', STORY, 10, 100),
  event('reading', READING, 15, 100),
  event('image', IMAGE, 28, 25),
  event('failed', 'うまく作れませんでした', 28, 0, 'image: out of memory'),
]

const meta = {
  title: '画面/ProgressPanel',
  component: ProgressPanel,
  args: { bookId: 'book', pageIndex: 1, jobId: 'job', onDone: fn() },
} satisfies Meta<typeof ProgressPanel>

export default meta

type Story = StoryObj<typeof meta>

export const WholePage: Story = {
  name: '最初から最後まで',
  beforeEach: fakeServer({ job: WHOLE_PAGE }, 700),
}

export const DrawingImage: Story = {
  name: '絵を描いている',
  beforeEach: fakeServer({ job: [event('image', IMAGE, 56, 75)] }, 0),
}

export const LoadingModel: Story = {
  name: 'モデルを準備している',
  beforeEach: fakeServer(
    { job: [event('reading', READING, 15, 100), event('loading', '絵のモデルを準備しています', 15)] },
    0,
  ),
}

export const FailedThenRetry: Story = {
  name: '失敗してやり直す',
  beforeEach: fakeServer({ job: FAILED_AT_IMAGE, retry: WHOLE_PAGE }, 700),
}

export const RetryFails: Story = {
  name: 'やり直しも失敗する',
  beforeEach: () => {
    const restore = fakeServer({ job: [FAILED_AT_IMAGE[3]] }, 0)()
    const originalFetch = globalThis.fetch
    setGlobal('fetch', async () => new Response('{}', { status: 409 }))
    return () => {
      setGlobal('fetch', originalFetch)
      restore()
    }
  },
}

const BOOK_JOB: ProgressEvent[] = [
  event('plan', '主人公を考えています', 0, 0),
  event('plan', '主人公を考えています', 15, 100),
  event('loading', 'おはなしのモデルを準備しています', 15),
  event('story', 'おはなしを考えています（1/3ページ）', 17, 100),
  event('story', 'おはなしを考えています（2/3ページ）', 20, 100),
  event('story', 'おはなしを考えています（3/3ページ）', 23, 100),
  event('reading', '読み方を確認しています（3/3ページ）', 27, 100),
  event('loading', '絵のモデルを準備しています', 27),
  event('image', '主人公の絵を描いています', 39, 100),
  event('image', '絵を描いています（1/3ページ）', 50, 100),
  event('image', '絵を描いています（2/3ページ）', 62, 100),
  event('image', '絵を描いています（3/3ページ）', 74, 100),
  event('textlayer', '文字を入れています（3/3ページ）', 78, 100),
  event('loading', '声のモデルを準備しています', 78),
  event('tts', '読み上げを録音しています（1/3ページ）', 85, 100),
  event('tts', '読み上げを録音しています（2/3ページ）', 92, 100),
  event('tts', '読み上げを録音しています（3/3ページ）', 100, 100),
  event('done', 'できあがりました', 100, 100),
]

export const WholeBook: Story = {
  name: '絵本をまとめて作る',
  args: { pageIndex: undefined },
  beforeEach: fakeServer({ job: BOOK_JOB }, 700),
}

export const WholeBookFails: Story = {
  name: '絵本をまとめて作るのに失敗する',
  args: { pageIndex: undefined },
  beforeEach: fakeServer({ job: [event('failed', 'うまく作れませんでした', 0, 0, 'plan: no usable plan')] }, 0),
}

export const Canceled: Story = {
  name: 'やめる',
  args: { pageIndex: undefined },
  beforeEach: fakeServer(
    {
      job: [event('image', '絵を描いています（2/3ページ）', 40, 50), event('canceled', 'やめました', 40, 0, 'image: ')],
    },
    3000,
  ),
}
