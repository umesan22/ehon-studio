import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent, within } from 'storybook/test'
import PageView from '@/components/PageView/PageView'
import type { Page, ProgressEvent } from '@/types'

function setGlobal(name: 'EventSource' | 'fetch', value: unknown): void {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true })
}

function event(stage: ProgressEvent['stage'], label: string, overall: number): ProgressEvent {
  return { stage, label, stage_percent: 0, overall_percent: overall, message: '' }
}

const JOB: ProgressEvent[] = [
  event('loading', '絵のモデルを準備しています', 15),
  event('image', '絵を描いています', 42),
  event('textlayer', '文字を入れています', 75),
  event('tts', '読み上げを録音しています', 91),
  event('done', 'できあがりました', 100),
]

function fakeServer(page: Page, { stepMs = 600, patchStatus = 200, regenerateStatus = 202 } = {}) {
  return () => {
    const originalEventSource = globalThis.EventSource
    const originalFetch = globalThis.fetch
    let jobs = 0

    class FakeEventSource {
      onmessage: ((message: MessageEvent<string>) => void) | null = null
      private timers: ReturnType<typeof setTimeout>[] = []

      constructor() {
        JOB.forEach((item, i) => {
          const send = (): void => this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(item) }))
          this.timers.push(setTimeout(send, stepMs * (i + 1)))
        })
      }

      close(): void {
        this.timers.forEach(clearTimeout)
      }
    }

    setGlobal('EventSource', FakeEventSource)
    setGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'PATCH') return new Response(JSON.stringify(page), { status: patchStatus })
      if (String(input).endsWith('/dictionary')) return new Response(init?.body ?? '[]', { status: 200 })
      jobs += 1
      return new Response(JSON.stringify({ job_id: `job${jobs}` }), { status: regenerateStatus })
    })
    return () => {
      setGlobal('EventSource', originalEventSource)
      setGlobal('fetch', originalFetch)
    }
  }
}

const PAGE: Page = {
  index: 1,
  text: 'こぎつねの コンは、もりの おくで ひかる きのみを みつけました。',
  reading: '',
  ruby: [],
  warnings: [],
  image_prompt: '',
  image: 'page_001.svg',
  image_with_text: 'page_001_text.svg',
  narration: true,
  // No audio file is served, so 読み上げを聞く stays silent here.
  audio: 'page_001.wav',
  tts_engine: 'kokoro',
  status: 'done',
  failed_stage: null,
}

const NO_AUDIO: Page = { ...PAGE, narration: false, audio: null, tts_engine: null }

const meta = {
  title: '画面/PageView',
  component: PageView,
  args: { bookId: 'book', page: PAGE, ageRange: '3-5', revision: 0, onChanged: fn() },
  beforeEach: fakeServer(PAGE),
} satisfies Meta<typeof PageView>

export default meta

type Story = StoryObj<typeof meta>

export const WithAudio: Story = {
  name: '音声があるページ',
}

export const WithoutAudio: Story = {
  name: '音声がないページ',
  args: { page: NO_AUDIO },
  beforeEach: fakeServer(NO_AUDIO),
}

export const Portrait: Story = {
  name: '縦長の絵',
  args: { page: { ...NO_AUDIO, image: 'page_002.svg', image_with_text: 'page_002_text.svg' } },
  beforeEach: fakeServer(NO_AUDIO),
}

export const WithSynopsis: Story = {
  name: 'あらすじがあるページ',
  args: { synopsisLine: 'コンが もりの おくで ひかる きのみを みつける。' },
}

export const Warnings: Story = {
  name: '読み方の確認',
  args: { page: { ...PAGE, warnings: ['方', '今日'] } },
}

export const Making: Story = {
  name: '作っている途中',
  args: {
    page: { ...PAGE, text: '', image: null, image_with_text: null, audio: null, status: 'running' },
    initialJobId: 'first',
  },
}

export const MakingWithoutJob: Story = {
  name: '作っている途中（ジョブがわからない）',
  args: { page: { ...PAGE, text: '', image: null, image_with_text: null, audio: null, status: 'running' } },
}

export const Canceled: Story = {
  name: '作るのをやめたページ',
  args: { page: { ...PAGE, image_with_text: null, audio: null, status: 'canceled', failed_stage: 'textlayer' } },
}

export const TextTooLong: Story = {
  name: '本文が目安を超えている',
  args: { ageRange: '0-2' },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '本文を編集' }))
    const textarea = canvas.getByLabelText('本文')
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'ころころ ころころ ちいさな どんぐりが さかみちを ころりん')
    await expect(canvas.getByText(/0〜2歳の目安の20文字を超えています/)).toBeVisible()
  },
}

export const SaveFails: Story = {
  name: '本文の保存に失敗する',
  beforeEach: fakeServer(PAGE, { patchStatus: 409 }),
}

export const RegenerateFails: Story = {
  name: '作り直しを始められない',
  beforeEach: fakeServer(PAGE, { regenerateStatus: 409 }),
}

export const ReadOnly: Story = {
  name: 'サンプル（見るだけ）',
  args: { page: { ...PAGE, warnings: ['方'] }, readOnly: true },
}
