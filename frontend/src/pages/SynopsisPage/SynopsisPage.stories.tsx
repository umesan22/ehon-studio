import type { Meta, StoryObj } from '@storybook/react-vite'
import { MemoryRouter, Route, Routes } from 'react-router'
import SynopsisPage from '@/pages/SynopsisPage/SynopsisPage'
import type { Book, ProgressEvent } from '@/types'

function setGlobal(name: 'EventSource' | 'fetch', value: unknown): void {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true })
}

function draft(overrides: Partial<Book> = {}): Book {
  return {
    id: 'book',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    page_count: 5,
    aspect: 'landscape',
    title: '',
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: true,
    created_at: '2026-12-21T12:00:00Z',
    pages: [],
    ...overrides,
  }
}

const PLANNED = draft({
  title: 'コンと どんぐり',
  character_sheet: 'コン: a small orange fox, with a big green scarf',
  synopsis: [
    '1. こぎつねの コンが もりへ でかける。',
    '2. ひかる どんぐりを みつける。',
    '3. どんぐりが ころころ にげだす。',
    '4. りすの ともだちと いっしょに おいかける。',
    '5. ふたりで どんぐりを わけて いえに かえる。',
  ].join('\n'),
})

const PLAN_JOB: ProgressEvent[] = [
  { stage: 'plan', label: '主人公を考えています', stage_percent: 30, overall_percent: 30, message: '' },
  { stage: 'plan', label: '主人公を考えています', stage_percent: 70, overall_percent: 70, message: '' },
  { stage: 'done', label: 'できあがりました', stage_percent: 100, overall_percent: 100, message: '' },
]

// The book is served as it is until the job of あらすじを作る ends, then with the plan.
function fakeServer(loaded: Book, { saveStatus = 200, stepMs = 800 } = {}) {
  return () => {
    const originalEventSource = globalThis.EventSource
    const originalFetch = globalThis.fetch
    let current = loaded

    class FakeEventSource {
      onmessage: ((message: MessageEvent<string>) => void) | null = null
      private timers: ReturnType<typeof setTimeout>[] = []

      constructor() {
        PLAN_JOB.forEach((item, i) => {
          const send = (): void => {
            if (item.stage === 'done') current = PLANNED
            this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(item) }))
          }
          this.timers.push(setTimeout(send, stepMs * (i + 1)))
        })
      }

      close(): void {
        this.timers.forEach(clearTimeout)
      }
    }

    setGlobal('EventSource', FakeEventSource)
    setGlobal('fetch', async (_input: RequestInfo | URL, init?: RequestInit) => {
      await new Promise((resolve) => setTimeout(resolve, 300))
      if (init?.method === 'PUT') return new Response(JSON.stringify(current), { status: saveStatus })
      if (init?.method === 'POST') return new Response(JSON.stringify({ job_id: 'job' }), { status: 202 })
      return new Response(JSON.stringify(current), { status: 200 })
    })
    return () => {
      setGlobal('EventSource', originalEventSource)
      setGlobal('fetch', originalFetch)
    }
  }
}

const meta = {
  title: '画面/SynopsisPage',
  component: SynopsisPage,
  decorators: [
    // parameters.routerState is the history state, such as the job of あらすじを作る.
    (Story, { parameters }) => (
      <MemoryRouter initialEntries={[{ pathname: '/books/book/synopsis', state: parameters.routerState as unknown }]}>
        <Routes>
          <Route path="/books/:id/synopsis" element={<Story />} />
          <Route path="/books/:id" element={<p>絵本の画面に移りました</p>} />
        </Routes>
      </MemoryRouter>
    ),
  ],
  beforeEach: fakeServer(PLANNED),
} satisfies Meta<typeof SynopsisPage>

export default meta

type Story = StoryObj<typeof meta>

export const Planned: Story = {
  name: 'モデルが作ったあらすじ',
}

export const Writing: Story = {
  name: '自分で書く（空から）',
  beforeEach: fakeServer(draft({ request_text: '' })),
}

export const Planning: Story = {
  name: 'あらすじを作っている途中',
  parameters: { routerState: { jobId: 'job' } },
  beforeEach: fakeServer(draft()),
}

export const SaveFails: Story = {
  name: '保存に失敗する',
  beforeEach: fakeServer(PLANNED, { saveStatus: 500 }),
}
