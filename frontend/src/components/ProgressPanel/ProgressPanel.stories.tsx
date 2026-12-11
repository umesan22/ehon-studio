import type { Meta, StoryObj } from '@storybook/react-vite'
import { fn } from 'storybook/test'
import type { ProgressEvent, ProgressStage } from '../../types'
import ProgressPanel from './ProgressPanel'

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
  beforeEach: fakeServer({ job: [event('reading', READING, 15, 100), event('loading', '絵のモデルを準備しています', 15)] }, 0),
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
